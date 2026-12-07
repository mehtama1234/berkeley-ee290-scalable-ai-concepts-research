package main

import (
	"bytes"
	"context"
	"fmt"
	"math"
	"math/rand"
	"net/http"
	"net/url"
	"strings"
	"sync"
	"sync/atomic"
	"time"
)

const (
	defaultShadowMaxInFlight = 8
	defaultShadowRingSize    = 100
	defaultShadowTimeout     = 30 * time.Second
)

// ShadowOutcome summarizes either the primary or shadow execution outcome.
type ShadowOutcome struct {
	StatusCode       int     `json:"status_code"`
	LatencyMs        float64 `json:"latency_ms"`
	TTFTMs           float64 `json:"ttft_ms"`
	TPOTMs           float64 `json:"tpot_ms"`
	PromptTokens     int     `json:"prompt_tokens"`
	CompletionTokens int     `json:"completion_tokens"`
	Error            string  `json:"error,omitempty"`
}

// ShadowComparison captures a primary-vs-shadow evaluation entry in the ring buffer.
type ShadowComparison struct {
	Timestamp         time.Time     `json:"timestamp"`
	TraceID           string        `json:"trace_id"`
	Path              string        `json:"path"`
	Primary           ShadowOutcome `json:"primary"`
	Shadow            ShadowOutcome `json:"shadow"`
	Diverged          bool          `json:"diverged"`
	DivergenceReasons []string      `json:"divergence_reasons,omitempty"`
	LatencyDeltaMs    float64       `json:"latency_delta_ms"`
	TokenDelta        int           `json:"token_delta"`
}

// ShadowSummary is returned by GET /v1/shadow/summary.
type ShadowSummary struct {
	Enabled          bool               `json:"enabled"`
	ShadowURL        string             `json:"shadow_url,omitempty"`
	SampleRate       float64            `json:"sample_rate"`
	MaxInFlight      int                `json:"max_inflight"`
	InFlight         int64              `json:"inflight"`
	TotalShadowed    uint64             `json:"total_shadowed"`
	TotalDropped     uint64             `json:"total_dropped"`
	TotalDivergences uint64             `json:"total_divergences"`
	RingCapacity     int                `json:"ring_capacity"`
	Comparisons      []ShadowComparison `json:"comparisons"`
}

// ShadowMirror dispatches bounded, non-blocking shadow requests in detached goroutines
// and records primary-vs-shadow comparisons into a bounded ring buffer.
type ShadowMirror struct {
	baseURL     *url.URL
	sampleRate  float64
	maxInFlight int
	timeout     time.Duration
	sem         chan struct{}
	client      *http.Client

	inFlight         atomic.Int64
	requestsTotal    atomic.Uint64
	droppedTotal     atomic.Uint64
	divergencesTotal atomic.Uint64

	mu      sync.RWMutex
	ring    []ShadowComparison
	ringPos int
	ringLen int
}

// NewShadowMirror validates configuration and builds a ShadowMirror.
// Returns (nil, nil) when rawURL is empty (shadowing disabled).
func NewShadowMirror(rawURL string, sampleRate float64, maxInFlight int, timeout time.Duration) (*ShadowMirror, error) {
	if math.IsNaN(sampleRate) || sampleRate < 0.0 || sampleRate > 1.0 {
		return nil, fmt.Errorf("shadow sample rate must be in [0.0, 1.0], got %v", sampleRate)
	}
	rawURL = strings.TrimSpace(rawURL)
	if rawURL == "" {
		return nil, nil
	}
	parsed, err := url.Parse(rawURL)
	if err != nil || parsed.Host == "" || (parsed.Scheme != "http" && parsed.Scheme != "https") || parsed.User != nil {
		if err == nil {
			err = fmt.Errorf("shadow URL must be an http(s) URL without user information")
		}
		return nil, fmt.Errorf("invalid shadow URL %q: %w", rawURL, err)
	}
	if maxInFlight <= 0 {
		maxInFlight = defaultShadowMaxInFlight
	}
	if timeout <= 0 {
		timeout = defaultShadowTimeout
	}
	transport := &http.Transport{
		Proxy:                 http.ProxyFromEnvironment,
		ResponseHeaderTimeout: timeout,
		IdleConnTimeout:       60 * time.Second,
		MaxIdleConns:          maxInFlight * 2,
		MaxIdleConnsPerHost:   maxInFlight,
	}
	return &ShadowMirror{
		baseURL:     parsed,
		sampleRate:  sampleRate,
		maxInFlight: maxInFlight,
		timeout:     timeout,
		sem:         make(chan struct{}, maxInFlight),
		client:      &http.Client{Transport: transport, Timeout: timeout},
		ring:        make([]ShadowComparison, defaultShadowRingSize),
	}, nil
}

func (s *ShadowMirror) shouldSample() bool {
	if s == nil || s.sampleRate <= 0.0 {
		return false
	}
	if s.sampleRate >= 1.0 {
		return true
	}
	return rand.Float64() < s.sampleRate
}

func sanitizeShadowHeaders(orig http.Header) http.Header {
	clean := make(http.Header)
	for k, vals := range orig {
		switch strings.ToLower(k) {
		case "authorization",
			"x-aetherstack-service-token",
			"x-aetherstack-tenant-assertion",
			"x-tenant-id",
			"cookie",
			"host",
			"content-length",
			"connection",
			"keep-alive",
			"proxy-authenticate",
			"proxy-authorization",
			"te",
			"trailers",
			"transfer-encoding",
			"upgrade":
			continue
		}
		copied := make([]string, len(vals))
		copy(copied, vals)
		clean[k] = copied
	}
	return clean
}

// MaybeMirror samples and dispatches a detached background shadow request without ever blocking the caller.
func (s *ShadowMirror) MaybeMirror(path string, origHeaders http.Header, body []byte, tc TraceContext, primary ShadowOutcome) {
	if !s.shouldSample() {
		return
	}
	select {
	case s.sem <- struct{}{}:
	default:
		s.droppedTotal.Add(1)
		return
	}

	bodyCopy := make([]byte, len(body))
	copy(bodyCopy, body)
	headersCopy := sanitizeShadowHeaders(origHeaders)
	if tc.Traceparent != "" {
		headersCopy.Set(traceparentHeader, tc.Traceparent)
	}
	headersCopy.Set("X-AetherStack-Shadow", "true")

	s.inFlight.Add(1)
	s.requestsTotal.Add(1)

	go func() {
		defer func() {
			s.inFlight.Add(-1)
			<-s.sem
		}()
		s.executeShadow(path, headersCopy, bodyCopy, tc, primary)
	}()
}

func (s *ShadowMirror) targetURL(requestPath string) string {
	u := *s.baseURL
	basePath := strings.TrimRight(u.Path, "/")
	if requestPath == "" {
		requestPath = "/v1/chat/completions"
	}
	if !strings.HasPrefix(requestPath, "/") {
		requestPath = "/" + requestPath
	}
	u.Path = basePath + requestPath
	u.RawPath = ""
	u.RawQuery = ""
	u.Fragment = ""
	return u.String()
}

func (s *ShadowMirror) executeShadow(path string, headers http.Header, body []byte, tc TraceContext, primary ShadowOutcome) {
	ctx, cancel := context.WithTimeout(context.Background(), s.timeout)
	defer cancel()

	dispatchStart := time.Now()
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, s.targetURL(path), bytes.NewReader(body))
	if err != nil {
		s.recordComparison(tc.TraceID, path, primary, ShadowOutcome{
			LatencyMs: roundMs(float64(time.Since(dispatchStart).Nanoseconds()) / 1e6),
			Error:     err.Error(),
		})
		return
	}
	req.Header = headers

	resp, err := s.client.Do(req)
	if err != nil {
		s.recordComparison(tc.TraceID, path, primary, ShadowOutcome{
			LatencyMs: roundMs(float64(time.Since(dispatchStart).Nanoseconds()) / 1e6),
			Error:     err.Error(),
		})
		return
	}
	defer resp.Body.Close()

	acct, readErr := accountHTTPResponseBody(resp.StatusCode, resp.Header.Get("Content-Type"), resp.Body, dispatchStart)
	shadowOutcome := ShadowOutcome{
		StatusCode:       acct.StatusCode,
		LatencyMs:        acct.TotalMs,
		TTFTMs:           acct.TTFTMs,
		TPOTMs:           acct.TPOTMs,
		PromptTokens:     acct.PromptTokens,
		CompletionTokens: acct.CompletionTokens,
	}
	if readErr != nil {
		shadowOutcome.Error = readErr.Error()
	}
	s.recordComparison(tc.TraceID, path, primary, shadowOutcome)
}

func (s *ShadowMirror) recordComparison(traceID, path string, primary, shadow ShadowOutcome) {
	var reasons []string
	if shadow.Error != "" {
		reasons = append(reasons, "transport_error")
	}
	if primary.StatusCode != shadow.StatusCode {
		reasons = append(reasons, fmt.Sprintf("status_mismatch:%d_vs_%d", primary.StatusCode, shadow.StatusCode))
	}
	if (primary.CompletionTokens > 0 || shadow.CompletionTokens > 0) && primary.CompletionTokens != shadow.CompletionTokens {
		reasons = append(reasons, fmt.Sprintf("token_count_mismatch:%d_vs_%d", primary.CompletionTokens, shadow.CompletionTokens))
	}
	diverged := len(reasons) > 0
	if diverged {
		s.divergencesTotal.Add(1)
	}

	entry := ShadowComparison{
		Timestamp:         time.Now().UTC(),
		TraceID:           traceID,
		Path:              path,
		Primary:           primary,
		Shadow:            shadow,
		Diverged:          diverged,
		DivergenceReasons: reasons,
		LatencyDeltaMs:    roundMs(shadow.LatencyMs - primary.LatencyMs),
		TokenDelta:        shadow.CompletionTokens - primary.CompletionTokens,
	}

	s.mu.Lock()
	s.ring[s.ringPos] = entry
	s.ringPos = (s.ringPos + 1) % len(s.ring)
	if s.ringLen < len(s.ring) {
		s.ringLen++
	}
	s.mu.Unlock()
}

// Summary returns a thread-safe snapshot of shadow metrics and the bounded comparison ring buffer.
func (s *ShadowMirror) Summary() ShadowSummary {
	if s == nil {
		return ShadowSummary{
			Enabled:      false,
			RingCapacity: defaultShadowRingSize,
			Comparisons:  []ShadowComparison{},
		}
	}
	s.mu.RLock()
	comparisons := make([]ShadowComparison, 0, s.ringLen)
	start := 0
	if s.ringLen == len(s.ring) {
		start = s.ringPos
	}
	for i := 0; i < s.ringLen; i++ {
		comparisons = append(comparisons, s.ring[(start+i)%len(s.ring)])
	}
	s.mu.RUnlock()

	return ShadowSummary{
		Enabled:          true,
		ShadowURL:        s.baseURL.String(),
		SampleRate:       s.sampleRate,
		MaxInFlight:      s.maxInFlight,
		InFlight:         s.inFlight.Load(),
		TotalShadowed:    s.requestsTotal.Load(),
		TotalDropped:     s.droppedTotal.Load(),
		TotalDivergences: s.divergencesTotal.Load(),
		RingCapacity:     len(s.ring),
		Comparisons:      comparisons,
	}
}

func (s *ShadowMirror) RequestsTotal() uint64 {
	if s == nil {
		return 0
	}
	return s.requestsTotal.Load()
}

func (s *ShadowMirror) DivergencesTotal() uint64 {
	if s == nil {
		return 0
	}
	return s.divergencesTotal.Load()
}

func (s *ShadowMirror) DroppedTotal() uint64 {
	if s == nil {
		return 0
	}
	return s.droppedTotal.Load()
}
