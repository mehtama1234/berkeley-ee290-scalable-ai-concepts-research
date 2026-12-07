package main

import (
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httputil"
	"net/url"
	"strings"
	"sync"
	"sync/atomic"
	"time"
	"unicode"
)

const maxChatRequestBytes int64 = 32 << 20

type chatUpstream struct {
	proxy      *httputil.ReverseProxy
	healthURL  *url.URL
	credential string
	healthy    *atomic.Bool
}

// ChatCompletionProxy forwards OpenAI-compatible chat requests to configured workers.
// The request context is preserved so client disconnects cancel upstream work.
type ChatCompletionProxy struct {
	upstreams     []chatUpstream
	tenantPools   map[string][]chatUpstream
	teamMode      bool
	semaphore     chan struct{}
	maxQueued     int64
	queueTimeout  time.Duration
	cursor        atomic.Uint64
	queueDepth    atomic.Int64
	inFlight      atomic.Int64
	requestsTotal atomic.Uint64
	errorsTotal   atomic.Uint64
	rejectedTotal atomic.Uint64
	configError   error
	healthEnabled atomic.Bool
	healthClient  *http.Client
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

func (p *ChatCompletionProxy) ServeHTTP(router *Router, w http.ResponseWriter, req *http.Request) {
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
	upstream, available := p.selectUpstream(upstreams)
	if !available {
		w.Header().Set("Retry-After", "1")
		writeChatError(w, http.StatusServiceUnavailable, "no_healthy_workers", "no healthy model worker is available for this tenant")
		return
	}
	if req.ContentLength > maxChatRequestBytes {
		writeChatError(w, http.StatusRequestEntityTooLarge, "request_too_large", "chat request exceeds the 32 MiB limit")
		return
	}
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
	req.Body = http.MaxBytesReader(w, req.Body, maxChatRequestBytes)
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

	upstream.proxy.ServeHTTP(w, req)
}

func (p *ChatCompletionProxy) metrics() string {
	return fmt.Sprintf(strings.Join([]string{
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
	}, "\n")+"\n", p.requestsTotal.Load(), p.errorsTotal.Load(), p.rejectedTotal.Load(), p.inFlight.Load(), p.queueDepth.Load(), p.healthyWorkers(), p.configuredWorkers())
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
