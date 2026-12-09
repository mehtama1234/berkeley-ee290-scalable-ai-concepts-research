package main

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/http/httputil"
	"net/url"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"time"
	"unicode"
)

const (
	maxChatRequestBytes      int64 = 32 << 20
	defaultGuardrailsTimeout       = 5 * time.Second
)

type chatUpstream struct {
	proxy      *httputil.ReverseProxy
	healthURL  *url.URL
	credential string
	healthy    *atomic.Bool
}

// GuardrailDecision mirrors the structured JSON decision returned by POST /v1/check.
type GuardrailDecision struct {
	Allowed          bool    `json:"allowed"`
	BlockedBy        string  `json:"blocked_by,omitempty"`
	Reason           string  `json:"reason,omitempty"`
	LatencyUs        float64 `json:"latency_us,omitempty"`
	SanitizedContext string  `json:"sanitized_context,omitempty"`
}

// ChatCompletionProxy forwards OpenAI-compatible chat requests to configured workers.
// The request context is preserved so client disconnects cancel upstream work.
type ChatCompletionProxy struct {
	upstreams              []chatUpstream
	prefillUpstreams       []chatUpstream
	tenantPools            map[string][]chatUpstream
	teamMode               bool
	semaphore              chan struct{}
	maxQueued              int64
	queueTimeout           time.Duration
	cursor                 atomic.Uint64
	queueDepth             atomic.Int64
	inFlight               atomic.Int64
	requestsTotal          atomic.Uint64
	proxyRequestsTotal     atomic.Uint64
	guardrailsBlockedTotal atomic.Uint64
	errorsTotal            atomic.Uint64
	rejectedTotal          atomic.Uint64
	configError            error
	healthEnabled          atomic.Bool
	healthClient           *http.Client
	guardrailsURL          *url.URL
	guardrailsToken        string
	guardrailsClient       *http.Client
	ttftNanosSum           atomic.Int64
	ttftCount              atomic.Uint64
	streamedTokensTotal    atomic.Uint64
	shadow                 *ShadowMirror
}

func NewChatCompletionProxy(upstreamURLs []string, maxInFlight, maxQueued int, queueTimeout time.Duration) (*ChatCompletionProxy, error) {
	if maxInFlight <= 0 {
		maxInFlight = 8
	}
	if maxQueued < 0 {
		return nil, fmt.Errorf("chat max queued must not be negative")
	}
	if queueTimeout <= 0 {
		queueTimeout = 5 * time.Second
	}
	proxy := &ChatCompletionProxy{
		semaphore:    make(chan struct{}, maxInFlight),
		maxQueued:    int64(maxQueued),
		queueTimeout: queueTimeout,
	}
	transport := &http.Transport{
		Proxy:                 http.ProxyFromEnvironment,
		ResponseHeaderTimeout: 180 * time.Second,
		IdleConnTimeout:       90 * time.Second,
		MaxIdleConns:          64,
		MaxIdleConnsPerHost:   maxInFlight,
	}
	for _, raw := range upstreamURLs {
		raw = strings.TrimSpace(raw)
		if raw == "" {
			continue
		}
		target, err := url.Parse(raw)
		if err != nil || target.Host == "" || (target.Scheme != "http" && target.Scheme != "https") || target.User != nil {
			if err == nil {
				err = fmt.Errorf("upstream must be an http(s) URL without user information")
			}
			return nil, fmt.Errorf("invalid chat upstream %q: %w", raw, err)
		}
		reverseProxy := httputil.NewSingleHostReverseProxy(target)
		originalDirector := reverseProxy.Director
		reverseProxy.Director = func(req *http.Request) {
			originalDirector(req)
			// Caller and internal service credentials must never reach a worker.
			req.Header.Del("X-AetherStack-Service-Token")
			req.Header.Del("X-AetherStack-Tenant-Assertion")
			req.Header.Del("X-Tenant-ID")
			req.Header.Del("Authorization")
			req.Header.Del("Cookie")
			if tc, ok := traceContextFromContext(req.Context()); ok {
				req.Header.Set(traceparentHeader, tc.Traceparent)
			}
		}
		reverseProxy.Transport = transport
		reverseProxy.FlushInterval = -1
		reverseProxy.ErrorHandler = func(w http.ResponseWriter, _ *http.Request, err error) {
			proxy.errorsTotal.Add(1)
			writeChatError(w, http.StatusBadGateway, "upstream_error", "configured model worker could not complete the request")
		}
		upstream := chatUpstream{proxy: reverseProxy, healthURL: target, healthy: &atomic.Bool{}}
		upstream.healthy.Store(true) // Checks are opt-in for library users; main enables them.
		proxy.upstreams = append(proxy.upstreams, upstream)
	}
	return proxy, nil
}

func (p *ChatCompletionProxy) ConfigureTenantPools(pools map[string][]string, credentials map[string]string) error {
	if len(pools) == 0 {
		return fmt.Errorf("tenant worker pools must not be empty")
	}
	p.tenantPools = make(map[string][]chatUpstream, len(pools))
	seen := make(map[string]string)
	for namespace, urls := range pools {
		if len(namespace) != 64 || strings.Trim(namespace, "0123456789abcdef") != "" || len(urls) == 0 || len(urls) > 16 {
			return fmt.Errorf("invalid tenant namespace or pool size")
		}
		credential := credentials[namespace]
		if credential != "" && (len(credential) < 32 || strings.IndexFunc(credential, unicode.IsSpace) >= 0) {
			return fmt.Errorf("tenant worker credentials must contain at least 32 non-whitespace characters")
		}
		pool, err := NewChatCompletionProxy(urls, cap(p.semaphore), int(p.maxQueued), p.queueTimeout)
		if err != nil {
			return err
		}
		for _, raw := range urls {
			canonical := strings.TrimRight(strings.TrimSpace(raw), "/")
			if previous, ok := seen[canonical]; ok && previous != namespace {
				return fmt.Errorf("worker destination is shared across tenant pools")
			}
			seen[canonical] = namespace
		}
		for _, upstream := range pool.upstreams {
			upstream.credential = credential
			upstream.proxy.ErrorHandler = func(w http.ResponseWriter, _ *http.Request, err error) {
				p.errorsTotal.Add(1)
				writeChatError(w, http.StatusBadGateway, "upstream_error", "configured model worker could not complete the request")
			}
			if credential != "" {
				originalDirector := upstream.proxy.Director
				workerCredential := credential
				upstream.proxy.Director = func(req *http.Request) {
					originalDirector(req)
					req.Header.Set("Authorization", "Bearer "+workerCredential)
				}
			}
			p.tenantPools[namespace] = append(p.tenantPools[namespace], upstream)
		}
	}
	for namespace := range credentials {
		if _, ok := pools[namespace]; !ok {
			return fmt.Errorf("credential configured for an unknown tenant namespace")
		}
	}
	return nil
}

// EnableHealthChecks starts bounded, active GET probes and fails closed until each worker passes.
func (p *ChatCompletionProxy) EnableHealthChecks(ctx context.Context, path string, interval, timeout time.Duration) error {
	if path == "" || !strings.HasPrefix(path, "/") || strings.ContainsAny(path, "?#") {
		return fmt.Errorf("worker health path must be an absolute path without query or fragment")
	}
	if interval <= 0 || timeout <= 0 || timeout >= interval {
		return fmt.Errorf("worker health timeout must be positive and shorter than the probe interval")
	}
	all := p.allUpstreams()
	if len(all) == 0 {
		return nil
	}
	for _, upstream := range all {
		u := *upstream.healthURL
		u.Path = path
		u.RawPath = ""
		u.RawQuery = ""
		u.Fragment = ""
		upstream.healthURL = &u
		upstream.healthy.Store(false)
	}
	p.healthClient = &http.Client{Timeout: timeout}
	p.healthEnabled.Store(true)
	go func() {
		p.checkHealthOnce(ctx)
		ticker := time.NewTicker(interval)
		defer ticker.Stop()
		for {
			select {
			case <-ctx.Done():
				return
			case <-ticker.C:
				p.checkHealthOnce(ctx)
			}
		}
	}()
	return nil
}

func (p *ChatCompletionProxy) allUpstreams() []*chatUpstream {
	var all []*chatUpstream
	for i := range p.upstreams {
		all = append(all, &p.upstreams[i])
	}
	for namespace := range p.tenantPools {
		pool := p.tenantPools[namespace]
		for i := range pool {
			all = append(all, &pool[i])
		}
	}
	return all
}

func (p *ChatCompletionProxy) configuredWorkers() int { return len(p.allUpstreams()) }

func (p *ChatCompletionProxy) checkHealthOnce(ctx context.Context) {
	all := p.allUpstreams()
	limit := make(chan struct{}, 16)
	var wg sync.WaitGroup
	for _, worker := range all {
		worker := worker
		select {
		case limit <- struct{}{}:
		case <-ctx.Done():
			return
		}
		wg.Add(1)
		go func() {
			defer wg.Done()
			defer func() { <-limit }()
			req, err := http.NewRequestWithContext(ctx, http.MethodGet, worker.healthURL.String(), nil)
			if err == nil && worker.credential != "" {
				req.Header.Set("Authorization", "Bearer "+worker.credential)
			}
			if err != nil {
				worker.healthy.Store(false)
				return
			}
			resp, err := p.healthClient.Do(req)
			if err != nil {
				worker.healthy.Store(false)
				return
			}
			_ = resp.Body.Close()
			worker.healthy.Store(resp.StatusCode >= 200 && resp.StatusCode < 300)
		}()
	}
	wg.Wait()
}

func (p *ChatCompletionProxy) healthyWorkers() int {
	count := 0
	for _, worker := range p.allUpstreams() {
		if !p.healthEnabled.Load() || worker.healthy.Load() {
			count++
		}
	}
	return count
}

func (p *ChatCompletionProxy) ConfigurePrefillUpstreams(urls []string) error {
	if len(urls) == 0 {
		return nil
	}
	pool, err := NewChatCompletionProxy(urls, cap(p.semaphore), int(p.maxQueued), p.queueTimeout)
	if err != nil {
		return fmt.Errorf("invalid prefill upstreams: %w", err)
	}
	p.prefillUpstreams = pool.upstreams
	return nil
}

// ConfigureGuardrails enables inline Plane 5 guardrails enforcement via POST <url>/v1/check.
func (p *ChatCompletionProxy) ConfigureGuardrails(rawURL, token string, timeout time.Duration) error {
	rawURL = strings.TrimSpace(rawURL)
	if rawURL == "" {
		return nil
	}
	parsed, err := url.Parse(rawURL)
	if err != nil || parsed.Host == "" || (parsed.Scheme != "http" && parsed.Scheme != "https") || parsed.User != nil {
		if err == nil {
			err = fmt.Errorf("guardrails URL must be an http(s) URL without user information")
		}
		return fmt.Errorf("invalid guardrails URL %q: %w", rawURL, err)
	}
	checkURL := *parsed
	basePath := strings.TrimRight(checkURL.Path, "/")
	if !strings.HasSuffix(basePath, "/v1/check") {
		checkURL.Path = basePath + "/v1/check"
	} else {
		checkURL.Path = basePath
	}
	checkURL.RawPath = ""
	checkURL.RawQuery = ""
	checkURL.Fragment = ""
	if timeout <= 0 {
		timeout = defaultGuardrailsTimeout
	}
	p.guardrailsURL = &checkURL
	p.guardrailsToken = strings.TrimSpace(token)
	p.guardrailsClient = &http.Client{Timeout: timeout}
	return nil
}

// ConfigureShadow enables bounded, non-blocking shadow-mirror evaluation.
func (p *ChatCompletionProxy) ConfigureShadow(rawURL string, sampleRate float64, maxInFlight int, timeout time.Duration) error {
	mirror, err := NewShadowMirror(rawURL, sampleRate, maxInFlight, timeout)
	if err != nil {
		return err
	}
	p.shadow = mirror
	return nil
}

// ShadowSummary returns the current shadow-mirror statistics and bounded comparison ring buffer.
func (p *ChatCompletionProxy) ShadowSummary() ShadowSummary {
	if p == nil || p.shadow == nil {
		return (*ShadowMirror)(nil).Summary()
	}
	return p.shadow.Summary()
}

type chatMessageProbe struct {
	Role    string          `json:"role"`
	Content json.RawMessage `json:"content"`
}

type chatCompletionProbe struct {
	Messages  []chatMessageProbe `json:"messages"`
	Prompt    string             `json:"prompt"`
	MaxTokens int                `json:"max_tokens"`
}

type parsedChatRequest struct {
	promptTokens int
	prefixHashes []string
	promptText   string
	maxTokens    int
}

func sha256Hex(s string) string {
	sum := sha256.Sum256([]byte(s))
	return hex.EncodeToString(sum[:])
}

func extractMessageText(raw json.RawMessage) string {
	if len(raw) == 0 {
		return ""
	}
	var text string
	if err := json.Unmarshal(raw, &text); err == nil {
		return text
	}
	var parts []struct {
		Text string `json:"text"`
	}
	if err := json.Unmarshal(raw, &parts); err == nil && len(parts) > 0 {
		var b strings.Builder
		for _, part := range parts {
			if part.Text == "" {
				continue
			}
			if b.Len() > 0 {
				b.WriteByte('\n')
			}
			b.WriteString(part.Text)
		}
		return b.String()
	}
	return ""
}

func inspectChatPayload(body []byte) parsedChatRequest {
	var probe chatCompletionProbe
	if len(body) == 0 || json.Unmarshal(body, &probe) != nil {
		return parsedChatRequest{}
	}

	var allText strings.Builder
	var prefixHashes []string

	if len(probe.Messages) > 0 {
		for _, m := range probe.Messages {
			content := extractMessageText(m.Content)
			if content != "" {
				if allText.Len() > 0 {
					allText.WriteByte('\n')
				}
				allText.WriteString(content)
			}
		}
		if len(probe.Messages) == 1 {
			m := probe.Messages[0]
			content := extractMessageText(m.Content)
			if content != "" || m.Role != "" {
				if len(content) > 256 {
					prefixHashes = append(prefixHashes, sha256Hex(m.Role+":"+content[:256]))
				}
				prefixHashes = append(prefixHashes, sha256Hex(m.Role+":"+content))
			}
		} else {
			limit := len(probe.Messages)
			if limit > 4 {
				limit = 4
			}
			var acc strings.Builder
			for i := 0; i < limit; i++ {
				m := probe.Messages[i]
				acc.WriteString(m.Role)
				acc.WriteByte(':')
				acc.WriteString(extractMessageText(m.Content))
				acc.WriteByte('\n')
				prefixHashes = append(prefixHashes, sha256Hex(acc.String()))
			}
		}
	}

	if probe.Prompt != "" {
		if allText.Len() > 0 {
			allText.WriteByte('\n')
		}
		allText.WriteString(probe.Prompt)
		if len(prefixHashes) == 0 {
			if len(probe.Prompt) > 256 {
				prefixHashes = append(prefixHashes, sha256Hex("prompt:"+probe.Prompt[:256]))
			}
			prefixHashes = append(prefixHashes, sha256Hex("prompt:"+probe.Prompt))
		}
	}

	promptText := allText.String()
	promptTokens := 0
	if len(promptText) > 0 {
		promptTokens = (len(promptText) + 3) / 4
	}
	return parsedChatRequest{
		promptTokens: promptTokens,
		prefixHashes: prefixHashes,
		promptText:   promptText,
		maxTokens:    probe.MaxTokens,
	}
}

func (p *ChatCompletionProxy) checkGuardrails(ctx context.Context, prompt string) (GuardrailDecision, error) {
	payload, err := json.Marshal(map[string]any{
		"prompt": prompt,
	})
	if err != nil {
		return GuardrailDecision{}, err
	}
	checkReq, err := http.NewRequestWithContext(ctx, http.MethodPost, p.guardrailsURL.String(), bytes.NewReader(payload))
	if err != nil {
		return GuardrailDecision{}, err
	}
	checkReq.Header.Set("Content-Type", "application/json")
	if p.guardrailsToken != "" {
		checkReq.Header.Set("X-AetherStack-Service-Token", p.guardrailsToken)
	}
	if tc, ok := traceContextFromContext(ctx); ok {
		checkReq.Header.Set(traceparentHeader, tc.Traceparent)
	}
	resp, err := p.guardrailsClient.Do(checkReq)
	if err != nil {
		return GuardrailDecision{}, err
	}
	defer resp.Body.Close()
	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		return GuardrailDecision{}, fmt.Errorf("guardrails returned HTTP %d", resp.StatusCode)
	}
	var decision GuardrailDecision
	if err := json.NewDecoder(io.LimitReader(resp.Body, 1<<20)).Decode(&decision); err != nil {
		return GuardrailDecision{}, err
	}
	return decision, nil
}

func parseWorkerIndex(workerID string) int {
	pos := strings.LastIndexByte(workerID, '-')
	if pos < 0 || pos+1 >= len(workerID) {
		return -1
	}
	idx, err := strconv.Atoi(workerID[pos+1:])
	if err != nil || idx < 0 {
		return -1
	}
	return idx
}

func (p *ChatCompletionProxy) selectUpstreamForWorker(pool []chatUpstream, workerID string) (chatUpstream, bool) {
	if len(pool) == 0 {
		return chatUpstream{}, false
	}
	if idx := parseWorkerIndex(workerID); idx >= 0 {
		cand := pool[idx%len(pool)]
		if !p.healthEnabled.Load() || cand.healthy.Load() {
			return cand, true
		}
	}
	return p.selectUpstream(pool)
}

func (p *ChatCompletionProxy) selectUpstream(pool []chatUpstream) (chatUpstream, bool) {
	eligible := make([]chatUpstream, 0, len(pool))
	for _, worker := range pool {
		if !p.healthEnabled.Load() || worker.healthy.Load() {
			eligible = append(eligible, worker)
		}
	}
	if len(eligible) == 0 {
		return chatUpstream{}, false
	}
	index := (p.cursor.Add(1) - 1) % uint64(len(eligible))
	return eligible[index], true
}

func writeChatError(w http.ResponseWriter, status int, code, message string) {
	w.Header().Set("Content-Type", "application/json")
	w.Header().Set("Cache-Control", "no-store")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(map[string]any{
		"error": map[string]string{"type": "server_error", "code": code, "message": message},
	})
}

func writeGuardrailBlocked(w http.ResponseWriter, decision GuardrailDecision) {
	msg := decision.Reason
	if msg == "" {
		msg = "request blocked by guardrails policy"
	}
	w.Header().Set("Content-Type", "application/json")
	w.Header().Set("Cache-Control", "no-store")
	w.WriteHeader(http.StatusForbidden)
	_ = json.NewEncoder(w).Encode(map[string]any{
		"error": map[string]string{
			"type":    "guardrail_blocked",
			"code":    "guardrail_blocked",
			"message": msg,
		},
		"guardrail": decision,
	})
}

func (p *ChatCompletionProxy) ServeHTTP(router *Router, w http.ResponseWriter, req *http.Request) {
	tc, ok := traceContextFromContext(req.Context())
	if !ok {
		tc = resolveTraceContext(req)
		req = req.WithContext(withTraceContext(req.Context(), tc))
	}
	w.Header().Set(traceIDHeader, tc.TraceID)

	if req.Method != http.MethodPost {
		writeChatError(w, http.StatusMethodNotAllowed, "method_not_allowed", "chat completions requires POST")
		return
	}
	if p.configError != nil {
		p.errorsTotal.Add(1)
		writeChatError(w, http.StatusServiceUnavailable, "invalid_upstream_config", "model worker configuration is invalid")
		return
	}
	upstreams := p.upstreams
	if p.teamMode {
		namespace, _ := req.Context().Value(tenantNamespaceContextKey{}).(string)
		upstreams = p.tenantPools[namespace]
		if len(upstreams) == 0 {
			writeChatError(w, http.StatusForbidden, "tenant_worker_unconfigured", "no model worker pool is configured for this tenant")
			return
		}
	}
	if len(upstreams) == 0 {
		writeChatError(w, http.StatusServiceUnavailable, "chat_proxy_unconfigured", "configure at least one model worker upstream")
		return
	}
	if req.ContentLength > maxChatRequestBytes {
		writeChatError(w, http.StatusRequestEntityTooLarge, "request_too_large", "chat request exceeds the 32 MiB limit")
		return
	}

	var bodyBytes []byte
	if req.Body != nil {
		limited := io.LimitReader(req.Body, maxChatRequestBytes+1)
		var err error
		bodyBytes, err = io.ReadAll(limited)
		_ = req.Body.Close()
		if err != nil {
			writeChatError(w, http.StatusBadRequest, "invalid_request_body", "could not read chat request body")
			return
		}
		if int64(len(bodyBytes)) > maxChatRequestBytes {
			writeChatError(w, http.StatusRequestEntityTooLarge, "request_too_large", "chat request exceeds the 32 MiB limit")
			return
		}
		req.Body = io.NopCloser(bytes.NewReader(bodyBytes))
		req.ContentLength = int64(len(bodyBytes))
		req.GetBody = func() (io.ReadCloser, error) {
			return io.NopCloser(bytes.NewReader(bodyBytes)), nil
		}
	}

	parsed := inspectChatPayload(bodyBytes)

	requestCtx, cancel := context.WithCancel(req.Context())
	watchDone := make(chan struct{})
	if notifier, ok := w.(http.CloseNotifier); ok {
		disconnected := notifier.CloseNotify()
		go func() {
			select {
			case <-disconnected:
				cancel()
			case <-requestCtx.Done():
			case <-watchDone:
			}
		}()
	}
	defer close(watchDone)
	defer cancel()
	req = req.WithContext(requestCtx)

	p.proxyRequestsTotal.Add(1)

	// Optional inline Plane 5 guardrails check before routing/proxying to any LLM worker.
	if p.guardrailsURL != nil {
		grDecision, err := p.checkGuardrails(requestCtx, parsed.promptText)
		if err != nil {
			p.errorsTotal.Add(1)
			writeChatError(w, http.StatusServiceUnavailable, "guardrails_unavailable", "inline guardrails check failed")
			return
		}
		if !grDecision.Allowed {
			p.guardrailsBlockedTotal.Add(1)
			writeGuardrailBlocked(w, grDecision)
			return
		}
	}

	var decision RouteDecision
	hasDecision := false
	if router != nil {
		decision = router.Route(RouteRequest{
			PromptTokens: parsed.promptTokens,
			PrefixHashes: parsed.prefixHashes,
		})
		hasDecision = true
	}

	var upstream chatUpstream
	var available bool
	if hasDecision {
		upstream, available = p.selectUpstreamForWorker(upstreams, decision.DecodeWorker)
	} else {
		upstream, available = p.selectUpstream(upstreams)
	}
	if !available {
		w.Header().Set("Retry-After", "1")
		writeChatError(w, http.StatusServiceUnavailable, "no_healthy_workers", "no healthy model worker is available for this tenant")
		return
	}

	if router != nil {
		router.EnterInteractive()
		defer router.LeaveInteractive()
	}
	p.requestsTotal.Add(1)

	queued := false
	select {
	case p.semaphore <- struct{}{}:
	default:
		depth := p.queueDepth.Add(1)
		if depth > p.maxQueued {
			p.queueDepth.Add(-1)
			p.rejectedTotal.Add(1)
			w.Header().Set("Retry-After", "1")
			writeChatError(w, http.StatusServiceUnavailable, "queue_full", "model worker queue is full")
			return
		}
		queued = true
		timer := time.NewTimer(p.queueTimeout)
		defer timer.Stop()
		select {
		case p.semaphore <- struct{}{}:
		case <-req.Context().Done():
			p.queueDepth.Add(-1)
			p.rejectedTotal.Add(1)
			return
		case <-timer.C:
			p.queueDepth.Add(-1)
			p.rejectedTotal.Add(1)
			w.Header().Set("Retry-After", "1")
			writeChatError(w, http.StatusServiceUnavailable, "queue_timeout", "no model worker became available before the queue timeout")
			return
		}
	}
	if queued {
		p.queueDepth.Add(-1)
	}
	defer func() { <-p.semaphore }()
	p.inFlight.Add(1)
	defer p.inFlight.Add(-1)

	if router != nil {
		router.inFlightInteractive.Add(1)
		router.preemptActiveRLVR()
		defer router.inFlightInteractive.Add(-1)
		if hasDecision {
			if worker, ok := router.decodeByID[decision.DecodeWorker]; ok {
				worker.inFlight.Add(1)
				defer worker.inFlight.Add(-1)
			}
		}
	}

	if hasDecision {
		w.Header().Set("X-AetherStack-Mode", decision.Mode)
		w.Header().Set("X-AetherStack-Worker", decision.DecodeWorker)
		w.Header().Set("X-AetherStack-Prefix-Hit", strconv.FormatBool(decision.PrefixHit))
		if decision.Mode == "disaggregated" && decision.PrefillWorker != "" {
			w.Header().Set("X-AetherStack-Prefill-Worker", decision.PrefillWorker)
		}
	}

	dispatchStart := time.Now()
	acctW := newAccountingResponseWriter(w, dispatchStart)
	upstream.proxy.ServeHTTP(acctW, req)
	acct := acctW.Finalize()

	if acct.FirstByteSeen && acct.StatusCode >= 200 && acct.StatusCode < 300 {
		p.ttftNanosSum.Add(acct.TTFTDuration.Nanoseconds())
		p.ttftCount.Add(1)
	}
	if acct.CompletionTokens > 0 {
		p.streamedTokensTotal.Add(uint64(acct.CompletionTokens))
	}
	if p.shadow != nil {
		p.shadow.MaybeMirror(req.URL.Path, req.Header, bodyBytes, tc, ShadowOutcome{
			StatusCode:       acct.StatusCode,
			LatencyMs:        acct.TotalMs,
			TTFTMs:           acct.TTFTMs,
			TPOTMs:           acct.TPOTMs,
			PromptTokens:     acct.PromptTokens,
			CompletionTokens: acct.CompletionTokens,
		})
	}
}

func (p *ChatCompletionProxy) metrics() string {
	ttftMsSum := float64(p.ttftNanosSum.Load()) / 1e6
	return fmt.Sprintf(strings.Join([]string{
		"# HELP aetherstack_router_proxy_requests_total Total OpenAI proxy requests handled by /v1/chat/completions.",
		"# TYPE aetherstack_router_proxy_requests_total counter",
		"aetherstack_router_proxy_requests_total %d",
		"# HELP aetherstack_router_guardrails_blocked_total Total proxy requests blocked by inline guardrails enforcement.",
		"# TYPE aetherstack_router_guardrails_blocked_total counter",
		"aetherstack_router_guardrails_blocked_total %d",
		"# HELP aetherstack_router_chat_requests_total Chat completion requests accepted by the proxy.",
		"# TYPE aetherstack_router_chat_requests_total counter",
		"aetherstack_router_chat_requests_total %d",
		"# HELP aetherstack_router_chat_upstream_errors_total Chat completion upstream errors.",
		"# TYPE aetherstack_router_chat_upstream_errors_total counter",
		"aetherstack_router_chat_upstream_errors_total %d",
		"# HELP aetherstack_router_chat_rejected_total Chat requests rejected by proxy backpressure.",
		"# TYPE aetherstack_router_chat_rejected_total counter",
		"aetherstack_router_chat_rejected_total %d",
		"# HELP aetherstack_router_chat_inflight Current chat requests executing at a model worker.",
		"# TYPE aetherstack_router_chat_inflight gauge",
		"aetherstack_router_chat_inflight %d",
		"# HELP aetherstack_router_chat_queue_depth Current chat requests waiting for a model worker.",
		"# TYPE aetherstack_router_chat_queue_depth gauge",
		"aetherstack_router_chat_queue_depth %d",
		"# HELP aetherstack_router_chat_healthy_workers Number of configured workers passing their latest active health probe.",
		"# TYPE aetherstack_router_chat_healthy_workers gauge",
		"aetherstack_router_chat_healthy_workers %d",
		"# HELP aetherstack_router_chat_configured_workers Total configured chat workers.",
		"# TYPE aetherstack_router_chat_configured_workers gauge",
		"aetherstack_router_chat_configured_workers %d",
		"# HELP aetherstack_router_ttft_ms_sum Cumulative time-to-first-token across completed chat responses in milliseconds.",
		"# TYPE aetherstack_router_ttft_ms_sum counter",
		"aetherstack_router_ttft_ms_sum %.3f",
		"# HELP aetherstack_router_ttft_ms_count Number of completed chat responses with recorded TTFT.",
		"# TYPE aetherstack_router_ttft_ms_count counter",
		"aetherstack_router_ttft_ms_count %d",
		"# HELP aetherstack_router_streamed_tokens_total Total completion tokens accounted across SSE streams and JSON chat responses.",
		"# TYPE aetherstack_router_streamed_tokens_total counter",
		"aetherstack_router_streamed_tokens_total %d",
		"# HELP aetherstack_router_shadow_requests_total Total shadow-mirror requests dispatched to the shadow upstream.",
		"# TYPE aetherstack_router_shadow_requests_total counter",
		"aetherstack_router_shadow_requests_total %d",
		"# HELP aetherstack_router_shadow_divergences_total Total shadow-mirror comparisons that diverged from primary status, tokens, or transport health.",
		"# TYPE aetherstack_router_shadow_divergences_total counter",
		"aetherstack_router_shadow_divergences_total %d",
	}, "\n")+"\n",
		p.proxyRequestsTotal.Load(),
		p.guardrailsBlockedTotal.Load(),
		p.requestsTotal.Load(),
		p.errorsTotal.Load(),
		p.rejectedTotal.Load(),
		p.inFlight.Load(),
		p.queueDepth.Load(),
		p.healthyWorkers(),
		p.configuredWorkers(),
		ttftMsSum,
		p.ttftCount.Load(),
		p.streamedTokensTotal.Load(),
		p.shadow.RequestsTotal(),
		p.shadow.DivergencesTotal(),
	)
}

func parseChatUpstreams(value string) ([]string, error) {
	if strings.TrimSpace(value) == "" {
		return nil, nil
	}
	parts := strings.Split(value, ",")
	upstreams := make([]string, 0, len(parts))
	for _, part := range parts {
		part = strings.TrimSpace(part)
		if part == "" {
			return nil, fmt.Errorf("chat upstream list contains an empty entry")
		}
		upstreams = append(upstreams, part)
	}
	return upstreams, nil
}

func parseTenantChatConfig(poolsJSON, credentialsJSON string) (map[string][]string, map[string]string, error) {
	pools := map[string][]string{}
	credentials := map[string]string{}
	if strings.TrimSpace(poolsJSON) != "" {
		if err := json.Unmarshal([]byte(poolsJSON), &pools); err != nil {
			return nil, nil, fmt.Errorf("invalid tenant worker pools JSON: %w", err)
		}
	}
	if strings.TrimSpace(credentialsJSON) != "" {
		if err := json.Unmarshal([]byte(credentialsJSON), &credentials); err != nil {
			return nil, nil, fmt.Errorf("invalid tenant worker credentials JSON: %w", err)
		}
	}
	if len(pools) > 1024 {
		return nil, nil, fmt.Errorf("tenant worker pool map exceeds 1024 tenants")
	}
	return pools, credentials, nil
}
