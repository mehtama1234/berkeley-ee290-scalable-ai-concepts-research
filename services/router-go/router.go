package main

import (
	"context"
	"crypto/subtle"
	"encoding/json"
	"fmt"
	"math"
	"net/http"
	"runtime"
	"sort"
	"strings"
	"sync"
	"sync/atomic"
	"time"
)

const (
	// DefaultKVBytesPerToken matches lab06_disaggregated_inference_and_kv_serving.py:
	// 2 (K,V) * 60 layers * 8 GQA KV heads * 128 head_dim * 2 bytes (BF16) = 245,760 bytes/token.
	DefaultKVBytesPerToken = 2 * 60 * 8 * 128 * 2

	// Disaggregation gate thresholds.
	MinDisaggPromptTokens    = 128
	MinDisaggRDMALinkGbps    = 100.0
	MaxRDMAOverPrefillRatio  = 0.25
	DefaultPrefillMsPerToken = 0.025

	latencyRingSize = 4096
)

// Config configures the Router pools and RDMA defaults.
type Config struct {
	PrefillWorkers          int
	DecodeWorkers           int
	RDMAGbps                float64
	MaxPrefixNodes          int
	ChatUpstreams           []string
	DecodeURLs              []string
	PrefillURLs             []string
	GuardrailsURL           string
	GuardrailsToken         string
	GuardrailsTimeout       time.Duration
	ShadowURL               string
	ShadowSampleRate        float64
	ShadowMaxInFlight       int
	ShadowTimeout           time.Duration
	TenantChatUpstreams     map[string][]string
	TenantWorkerCredentials map[string]string
	ChatMaxInFlight         int
	ChatMaxQueued           int
	ChatQueueTimeout        time.Duration
	ServiceToken            string
	ChatServiceToken        string
	TenantAssertionSecret   string
	TeamMode                bool
}

// Worker represents a prefill or decode inference worker slot.
type Worker struct {
	ID            string
	Role          string // "prefill" or "decode"
	inFlight      atomic.Int64
	rlvrLeased    atomic.Int64
	totalAssigned atomic.Uint64
}

// prefixNode is a node in the thread-safe radix/prefix KV affinity tree.
type prefixNode struct {
	children map[string]*prefixNode
	workerID string
	hits     uint64
}

// PrefixAffinityTable maps prompt prefix hash sequences to preferred decode workers
// for KV cache reuse using longest-prefix matching.
type PrefixAffinityTable struct {
	mu       sync.RWMutex
	root     *prefixNode
	nodes    int
	maxNodes int
}

// NewPrefixAffinityTable creates a bounded, thread-safe prefix affinity tree.
func NewPrefixAffinityTable(maxNodes int) *PrefixAffinityTable {
	if maxNodes <= 0 {
		maxNodes = 65536
	}
	return &PrefixAffinityTable{
		root:     &prefixNode{children: make(map[string]*prefixNode)},
		nodes:    1,
		maxNodes: maxNodes,
	}
}

// Lookup finds the deepest matching prefix hash with an assigned decode worker.
func (t *PrefixAffinityTable) Lookup(hashes []string) (workerID string, matchedLen int, hit bool) {
	if len(hashes) == 0 {
		return "", 0, false
	}
	t.mu.RLock()
	defer t.mu.RUnlock()

	curr := t.root
	for i, h := range hashes {
		if h == "" {
			continue
		}
		next, ok := curr.children[h]
		if !ok {
			break
		}
		curr = next
		if curr.workerID != "" {
			workerID = curr.workerID
			matchedLen = i + 1
			hit = true
		}
	}
	return workerID, matchedLen, hit
}

// Record inserts or updates a prompt prefix hash sequence mapped to workerID.
func (t *PrefixAffinityTable) Record(hashes []string, workerID string) {
	if len(hashes) == 0 || workerID == "" {
		return
	}
	t.mu.Lock()
	defer t.mu.Unlock()

	// Prevent unbounded memory growth under adversarial high-cardinality prefixes.
	if t.nodes+len(hashes) > t.maxNodes {
		t.root = &prefixNode{children: make(map[string]*prefixNode)}
		t.nodes = 1
	}

	curr := t.root
	for _, h := range hashes {
		if h == "" {
			continue
		}
		next, ok := curr.children[h]
		if !ok {
			next = &prefixNode{children: make(map[string]*prefixNode)}
			curr.children[h] = next
			t.nodes++
		}
		curr = next
		if curr.workerID == "" {
			curr.workerID = workerID
		}
	}
	curr.workerID = workerID
	curr.hits++
}

// Size returns the current number of nodes in the prefix tree.
func (t *PrefixAffinityTable) Size() int {
	t.mu.RLock()
	defer t.mu.RUnlock()
	return t.nodes
}

// RouteRequest is the input payload to POST /v1/route and Router.Route.
type RouteRequest struct {
	RequestID       string   `json:"request_id,omitempty"`
	PromptTokens    int      `json:"prompt_tokens"`
	RDMALinkGbps    float64  `json:"rdma_link_gbps,omitempty"`
	PrefillMsEst    float64  `json:"prefill_ms_est,omitempty"`
	KVBytesPerToken int      `json:"kv_bytes_per_token,omitempty"`
	PrefixHashes    []string `json:"prefix_hashes,omitempty"`
	PrefixHash      string   `json:"prefix_hash,omitempty"`
}

// RouteDecision is the routing decision returned by Router.Route and POST /v1/route.
type RouteDecision struct {
	RequestID         string  `json:"request_id,omitempty"`
	Mode              string  `json:"mode"` // "disaggregated" or "colocated"
	PrefillWorker     string  `json:"prefill_worker"`
	DecodeWorker      string  `json:"decode_worker"`
	PrefixHit         bool    `json:"prefix_hit"`
	MatchedPrefixLen  int     `json:"matched_prefix_len"`
	RDMAHandoff       bool    `json:"rdma_handoff"`
	EstKVGigabytes    float64 `json:"est_kv_gb"`
	EstRDMATransferMs float64 `json:"est_rdma_transfer_ms"`
	PrefillMsEst      float64 `json:"prefill_ms_est"`
	OverheadUs        float64 `json:"overhead_us"`
	Reason            string  `json:"reason"`
}

// RLVRLeaseRequest is the input payload to POST /v1/rlvr/lease and Router.RouteRLVR.
type RLVRLeaseRequest struct {
	RolloutID             string `json:"rollout_id,omitempty"`
	BatchSize             int    `json:"batch_size,omitempty"`
	InteractiveQueueDepth *int64 `json:"interactive_queue_depth,omitempty"`
}

// RLVRLeaseDecision describes whether an off-peak RLVR rollout slot was leased or preempted.
type RLVRLeaseDecision struct {
	RolloutID             string  `json:"rollout_id,omitempty"`
	Admitted              bool    `json:"admitted"`
	Preempted             bool    `json:"preempted"`
	Action                string  `json:"action"`
	WorkerID              string  `json:"worker_id,omitempty"`
	InteractiveQueueDepth int64   `json:"interactive_queue_depth"`
	OverheadUs            float64 `json:"overhead_us"`
	Reason                string  `json:"reason"`
}

// Router is a native, non-GIL disaggregated prefill-decode and prefix-aware request router.
type Router struct {
	prefillWorkers    []*Worker
	decodeWorkers     []*Worker
	decodeByID        map[string]*Worker
	defaultRDMA       float64
	prefixTable       *PrefixAffinityTable
	chatProxy         *ChatCompletionProxy
	serviceToken      string
	chatServiceToken  string
	teamMode          bool
	assertionVerifier *TenantAssertionVerifier

	prefillCursor atomic.Uint64
	decodeCursor  atomic.Uint64

	interactiveQueueDepth atomic.Int64
	inFlightInteractive   atomic.Int64
	draining              atomic.Bool

	// Prometheus counters
	requestsTotal      atomic.Uint64
	prefixHitsTotal    atomic.Uint64
	disaggTotal        atomic.Uint64
	colocatedTotal     atomic.Uint64
	rlvrLeasedTotal    atomic.Uint64
	rlvrPreemptedTotal atomic.Uint64

	// Lock-free latency ring buffer (stores routing overhead in nanoseconds)
	latencies    [latencyRingSize]atomic.Int64
	latencyIndex atomic.Uint64
	latencyCount atomic.Uint64
}

// NewRouter constructs a Router with the requested worker pools and RDMA bandwidth.
func NewRouter(cfg Config) *Router {
	if cfg.PrefillWorkers <= 0 {
		if len(cfg.PrefillURLs) > 0 {
			cfg.PrefillWorkers = len(cfg.PrefillURLs)
		} else {
			cfg.PrefillWorkers = 4
		}
	}
	if cfg.DecodeWorkers <= 0 {
		if len(cfg.DecodeURLs) > 0 {
			cfg.DecodeWorkers = len(cfg.DecodeURLs)
		} else {
			cfg.DecodeWorkers = 4
		}
	}
	if cfg.RDMAGbps <= 0 {
		cfg.RDMAGbps = 400.0
	}

	prefill := make([]*Worker, cfg.PrefillWorkers)
	for i := 0; i < cfg.PrefillWorkers; i++ {
		prefill[i] = &Worker{
			ID:   fmt.Sprintf("prefill-%d", i),
			Role: "prefill",
		}
	}

	decode := make([]*Worker, cfg.DecodeWorkers)
	decodeByID := make(map[string]*Worker, cfg.DecodeWorkers)
	for i := 0; i < cfg.DecodeWorkers; i++ {
		w := &Worker{
			ID:   fmt.Sprintf("decode-%d", i),
			Role: "decode",
		}
		decode[i] = w
		decodeByID[w.ID] = w
	}

	decodeURLs := cfg.ChatUpstreams
	if len(cfg.DecodeURLs) > 0 {
		decodeURLs = cfg.DecodeURLs
	}

	chatProxy, proxyErr := NewChatCompletionProxy(decodeURLs, cfg.ChatMaxInFlight, cfg.ChatMaxQueued, cfg.ChatQueueTimeout)
	if proxyErr != nil {
		chatProxy, _ = NewChatCompletionProxy(nil, cfg.ChatMaxInFlight, cfg.ChatMaxQueued, cfg.ChatQueueTimeout)
		chatProxy.configError = proxyErr
	}
	if len(cfg.PrefillURLs) > 0 && chatProxy.configError == nil {
		if err := chatProxy.ConfigurePrefillUpstreams(cfg.PrefillURLs); err != nil {
			chatProxy.configError = err
		}
	}
	if strings.TrimSpace(cfg.GuardrailsURL) != "" && chatProxy.configError == nil {
		if err := chatProxy.ConfigureGuardrails(cfg.GuardrailsURL, cfg.GuardrailsToken, cfg.GuardrailsTimeout); err != nil {
			chatProxy.configError = err
		}
	}
	if (strings.TrimSpace(cfg.ShadowURL) != "" || cfg.ShadowSampleRate != 0) && chatProxy.configError == nil {
		if err := chatProxy.ConfigureShadow(cfg.ShadowURL, cfg.ShadowSampleRate, cfg.ShadowMaxInFlight, cfg.ShadowTimeout); err != nil {
			chatProxy.configError = err
		}
	}
	if cfg.TeamMode {
		chatProxy.teamMode = true
		if len(decodeURLs) != 0 || len(cfg.PrefillURLs) != 0 {
			chatProxy.configError = fmt.Errorf("shared chat worker pool is forbidden in team mode")
		}
		if err := chatProxy.ConfigureTenantPools(cfg.TenantChatUpstreams, cfg.TenantWorkerCredentials); err != nil {
			chatProxy.configError = err
		}
	}
	return &Router{
		prefillWorkers:    prefill,
		decodeWorkers:     decode,
		decodeByID:        decodeByID,
		defaultRDMA:       cfg.RDMAGbps,
		prefixTable:       NewPrefixAffinityTable(cfg.MaxPrefixNodes),
		chatProxy:         chatProxy,
		serviceToken:      cfg.ServiceToken,
		chatServiceToken:  cfg.ChatServiceToken,
		teamMode:          cfg.TeamMode,
		assertionVerifier: newTenantAssertionVerifier(cfg.TenantAssertionSecret, "aetherstack-router"),
	}
}

// EnterInteractive increments active interactive queue depth and preempts any leased RLVR slots.
func (r *Router) EnterInteractive() int64 {
	depth := r.interactiveQueueDepth.Add(1)
	r.preemptActiveRLVR()
	return depth
}

// LeaveInteractive decrements active interactive queue depth (clamped at 0).
func (r *Router) LeaveInteractive() int64 {
	for {
		cur := r.interactiveQueueDepth.Load()
		if cur <= 0 {
			return 0
		}
		if r.interactiveQueueDepth.CompareAndSwap(cur, cur-1) {
			return cur - 1
		}
	}
}

// SetInteractiveQueueDepth sets the interactive queue depth explicitly (useful for tests/hooks).
func (r *Router) SetInteractiveQueueDepth(depth int64) {
	if depth < 0 {
		depth = 0
	}
	r.interactiveQueueDepth.Store(depth)
	if depth > 0 {
		r.preemptActiveRLVR()
	}
}

// InteractiveQueueDepth returns the current interactive queue depth.
func (r *Router) InteractiveQueueDepth() int64 {
	return r.interactiveQueueDepth.Load()
}

// InFlightInteractive returns the current number of active in-flight interactive proxy requests.
func (r *Router) InFlightInteractive() int64 {
	return r.inFlightInteractive.Load()
}

// SetDraining toggles the graceful-drain readiness state surfaced by GET /readyz.
func (r *Router) SetDraining(draining bool) {
	r.draining.Store(draining)
}

// IsDraining reports whether the router is currently draining for graceful shutdown.
func (r *Router) IsDraining() bool {
	return r.draining.Load()
}

func (r *Router) preemptActiveRLVR() {
	for _, w := range r.decodeWorkers {
		w.rlvrLeased.Store(0)
	}
}

func normalizePrefixHashes(req RouteRequest) []string {
	if len(req.PrefixHashes) > 0 {
		return req.PrefixHashes
	}
	if req.PrefixHash == "" {
		return nil
	}
	if strings.Contains(req.PrefixHash, "/") {
		return strings.Split(req.PrefixHash, "/")
	}
	if strings.Contains(req.PrefixHash, ":") {
		return strings.Split(req.PrefixHash, ":")
	}
	return []string{req.PrefixHash}
}

func (r *Router) selectLeastLoaded(pool []*Worker, cursor *atomic.Uint64) *Worker {
	n := uint64(len(pool))
	start := cursor.Add(1) - 1
	best := pool[start%n]
	bestLoad := best.inFlight.Load()
	for i := uint64(1); i < n; i++ {
		cand := pool[(start+i)%n]
		load := cand.inFlight.Load()
		if load < bestLoad {
			best = cand
			bestLoad = load
		}
	}
	return best
}

func (r *Router) recordLatency(d time.Duration) {
	idx := r.latencyIndex.Add(1) - 1
	r.latencies[idx%latencyRingSize].Store(d.Nanoseconds())
	r.latencyCount.Add(1)
}

// OverheadPercentilesUs returns (p50, p99) router overhead in microseconds from the lock-free ring buffer.
func (r *Router) OverheadPercentilesUs() (p50 float64, p99 float64) {
	count := r.latencyCount.Load()
	if count == 0 {
		return 0, 0
	}
	n := int(count)
	if n > latencyRingSize {
		n = latencyRingSize
	}
	samples := make([]int64, n)
	for i := 0; i < n; i++ {
		samples[i] = r.latencies[i].Load()
	}
	sort.Slice(samples, func(i, j int) bool { return samples[i] < samples[j] })

	p50Idx := int(math.Ceil(0.50*float64(n))) - 1
	p99Idx := int(math.Ceil(0.99*float64(n))) - 1
	if p50Idx < 0 {
		p50Idx = 0
	}
	if p99Idx < 0 {
		p99Idx = 0
	}
	if p99Idx >= n {
		p99Idx = n - 1
	}
	return float64(samples[p50Idx]) / 1000.0, float64(samples[p99Idx]) / 1000.0
}

// Route evaluates the Disaggregation Gate and Prefix Affinity Table for an incoming inference request.
func (r *Router) Route(req RouteRequest) RouteDecision {
	start := time.Now()
	r.requestsTotal.Add(1)

	rdmaGbps := req.RDMALinkGbps
	if rdmaGbps <= 0 {
		rdmaGbps = r.defaultRDMA
	}
	kvBytesPerTok := req.KVBytesPerToken
	if kvBytesPerTok <= 0 {
		kvBytesPerTok = DefaultKVBytesPerToken
	}
	prefillMs := req.PrefillMsEst
	if prefillMs <= 0 && req.PromptTokens > 0 {
		prefillMs = float64(req.PromptTokens) * DefaultPrefillMsPerToken
	}

	kvGB := (float64(req.PromptTokens) * float64(kvBytesPerTok)) / 1e9
	rdmaBWGBs := rdmaGbps / 8.0
	rdmaTransferMs := math.Inf(1)
	if rdmaBWGBs > 0 {
		rdmaTransferMs = (kvGB / rdmaBWGBs) * 1000.0
	}

	// Prefix KV affinity lookup (longest-prefix match)
	hashes := normalizePrefixHashes(req)
	matchedWorkerID, matchedLen, prefixHit := r.prefixTable.Lookup(hashes)
	var decodeWorker *Worker
	if prefixHit {
		if w, ok := r.decodeByID[matchedWorkerID]; ok {
			decodeWorker = w
			r.prefixHitsTotal.Add(1)
		} else {
			prefixHit = false
			matchedLen = 0
		}
	}
	if decodeWorker == nil {
		decodeWorker = r.selectLeastLoaded(r.decodeWorkers, &r.decodeCursor)
		if len(hashes) > 0 {
			r.prefixTable.Record(hashes, decodeWorker.ID)
		}
	} else if len(hashes) > matchedLen {
		// Extend the radix tree with the deeper suffix on the same worker.
		r.prefixTable.Record(hashes, decodeWorker.ID)
	}

	// Disaggregation Gate:
	// Route to disaggregated mode ONLY if:
	//   1. prompt_tokens >= 128
	//   2. rdma_link_gbps >= 100
	//   3. estimated RDMA KV transfer < 0.25 * prefill_ms_est
	// Otherwise auto-collapse to colocated mode (prevents 10G Ethernet cliff).
	var mode, prefillWorkerID, reason string
	var rdmaHandoff bool

	switch {
	case req.PromptTokens < MinDisaggPromptTokens:
		mode = "colocated"
		prefillWorkerID = decodeWorker.ID
		reason = fmt.Sprintf("colocated_auto_collapse: prompt_tokens=%d < %d", req.PromptTokens, MinDisaggPromptTokens)
		r.colocatedTotal.Add(1)
	case rdmaGbps < MinDisaggRDMALinkGbps:
		mode = "colocated"
		prefillWorkerID = decodeWorker.ID
		reason = fmt.Sprintf("colocated_auto_collapse: rdma_link_gbps=%.1f < %.1f (avoids 10G Ethernet cliff)", rdmaGbps, MinDisaggRDMALinkGbps)
		r.colocatedTotal.Add(1)
	case prefillMs <= 0 || rdmaTransferMs >= MaxRDMAOverPrefillRatio*prefillMs:
		mode = "colocated"
		prefillWorkerID = decodeWorker.ID
		reason = fmt.Sprintf("colocated_auto_collapse: rdma_transfer_ms=%.2f >= 0.25*prefill_ms_est(%.2f)", rdmaTransferMs, MaxRDMAOverPrefillRatio*prefillMs)
		r.colocatedTotal.Add(1)
	default:
		mode = "disaggregated"
		pw := r.selectLeastLoaded(r.prefillWorkers, &r.prefillCursor)
		pw.totalAssigned.Add(1)
		prefillWorkerID = pw.ID
		rdmaHandoff = true
		reason = fmt.Sprintf("disaggregated: prompt_tokens=%d, rdma=%.0fGbps, kv_transfer=%.2fms < 0.25*prefill(%.2fms)", req.PromptTokens, rdmaGbps, rdmaTransferMs, MaxRDMAOverPrefillRatio*prefillMs)
		r.disaggTotal.Add(1)
	}

	decodeWorker.totalAssigned.Add(1)

	elapsed := time.Since(start)
	r.recordLatency(elapsed)

	return RouteDecision{
		RequestID:         req.RequestID,
		Mode:              mode,
		PrefillWorker:     prefillWorkerID,
		DecodeWorker:      decodeWorker.ID,
		PrefixHit:         prefixHit,
		MatchedPrefixLen:  matchedLen,
		RDMAHandoff:       rdmaHandoff,
		EstKVGigabytes:    math.Round(kvGB*1e6) / 1e6,
		EstRDMATransferMs: math.Round(rdmaTransferMs*1e3) / 1e3,
		PrefillMsEst:      math.Round(prefillMs*1e3) / 1e3,
		OverheadUs:        float64(elapsed.Nanoseconds()) / 1000.0,
		Reason:            reason,
	}
}

// RouteRLVR leases an idle decode worker slot to Plane 3 RLVR rollouts ONLY when
// interactive queue depth == 0 and in-flight interactive traffic == 0, and
// immediately preempts/defers when interactive traffic is present.
func (r *Router) RouteRLVR(req RLVRLeaseRequest) RLVRLeaseDecision {
	start := time.Now()
	queueDepth := r.interactiveQueueDepth.Load()
	if inFlight := r.inFlightInteractive.Load(); inFlight > queueDepth {
		queueDepth = inFlight
	}
	if req.InteractiveQueueDepth != nil && *req.InteractiveQueueDepth > queueDepth {
		queueDepth = *req.InteractiveQueueDepth
	}

	if queueDepth > 0 {
		r.preemptActiveRLVR()
		r.rlvrPreemptedTotal.Add(1)
		elapsed := time.Since(start)
		r.recordLatency(elapsed)
		return RLVRLeaseDecision{
			RolloutID:             req.RolloutID,
			Admitted:              false,
			Preempted:             true,
			Action:                "preempt_and_defer",
			InteractiveQueueDepth: queueDepth,
			OverheadUs:            float64(elapsed.Nanoseconds()) / 1000.0,
			Reason:                fmt.Sprintf("preempted: interactive_queue_depth=%d > 0", queueDepth),
		}
	}

	// Pick an idle decode worker (inFlight == 0) with the fewest active RLVR leases.
	var best *Worker
	bestRLVR := int64(math.MaxInt64)
	n := uint64(len(r.decodeWorkers))
	offset := r.decodeCursor.Add(1) - 1
	for i := uint64(0); i < n; i++ {
		w := r.decodeWorkers[(offset+i)%n]
		if w.inFlight.Load() == 0 {
			rlvr := w.rlvrLeased.Load()
			if rlvr < bestRLVR {
				best = w
				bestRLVR = rlvr
			}
		}
	}

	if best == nil {
		r.rlvrPreemptedTotal.Add(1)
		elapsed := time.Since(start)
		r.recordLatency(elapsed)
		return RLVRLeaseDecision{
			RolloutID:             req.RolloutID,
			Admitted:              false,
			Preempted:             true,
			Action:                "deferred_no_idle_decode_slot",
			InteractiveQueueDepth: queueDepth,
			OverheadUs:            float64(elapsed.Nanoseconds()) / 1000.0,
			Reason:                "deferred: all decode workers busy",
		}
	}

	best.rlvrLeased.Add(1)
	r.rlvrLeasedTotal.Add(1)
	elapsed := time.Since(start)
	r.recordLatency(elapsed)

	return RLVRLeaseDecision{
		RolloutID:             req.RolloutID,
		Admitted:              true,
		Preempted:             false,
		Action:                "leased",
		WorkerID:              best.ID,
		InteractiveQueueDepth: queueDepth,
		OverheadUs:            float64(elapsed.Nanoseconds()) / 1000.0,
		Reason:                fmt.Sprintf("leased_off_peak: interactive_queue_depth=0, idle decode worker=%s", best.ID),
	}
}

// MetricsText renders standard Prometheus text exposition metrics.
func (r *Router) MetricsText() string {
	_, p99Us := r.OverheadPercentilesUs()
	var b strings.Builder
	b.Grow(1536)

	fmt.Fprintf(&b, "# HELP aetherstack_router_requests_total Total inference routing requests processed.\n")
	fmt.Fprintf(&b, "# TYPE aetherstack_router_requests_total counter\n")
	fmt.Fprintf(&b, "aetherstack_router_requests_total %d\n", r.requestsTotal.Load())

	fmt.Fprintf(&b, "# HELP aetherstack_router_prefix_hits_total Total radix/longest-prefix KV cache affinity hits.\n")
	fmt.Fprintf(&b, "# TYPE aetherstack_router_prefix_hits_total counter\n")
	fmt.Fprintf(&b, "aetherstack_router_prefix_hits_total %d\n", r.prefixHitsTotal.Load())

	fmt.Fprintf(&b, "# HELP aetherstack_router_disagg_total Total requests routed to disaggregated prefill-decode mode.\n")
	fmt.Fprintf(&b, "# TYPE aetherstack_router_disagg_total counter\n")
	fmt.Fprintf(&b, "aetherstack_router_disagg_total %d\n", r.disaggTotal.Load())

	fmt.Fprintf(&b, "# HELP aetherstack_router_colocated_total Total requests auto-collapsed to colocated mode.\n")
	fmt.Fprintf(&b, "# TYPE aetherstack_router_colocated_total counter\n")
	fmt.Fprintf(&b, "aetherstack_router_colocated_total %d\n", r.colocatedTotal.Load())

	fmt.Fprintf(&b, "# HELP aetherstack_router_rlvr_leased_total Total off-peak RLVR rollout slots leased on idle decode workers.\n")
	fmt.Fprintf(&b, "# TYPE aetherstack_router_rlvr_leased_total counter\n")
	fmt.Fprintf(&b, "aetherstack_router_rlvr_leased_total %d\n", r.rlvrLeasedTotal.Load())

	fmt.Fprintf(&b, "# HELP aetherstack_router_p99_overhead_us P99 router decision overhead in microseconds.\n")
	fmt.Fprintf(&b, "# TYPE aetherstack_router_p99_overhead_us gauge\n")
	fmt.Fprintf(&b, "aetherstack_router_p99_overhead_us %.3f\n", p99Us)

	fmt.Fprintf(&b, "# HELP aetherstack_router_cpu_goroutines Current number of active Go runtime goroutines.\n")
	fmt.Fprintf(&b, "# TYPE aetherstack_router_cpu_goroutines gauge\n")
	fmt.Fprintf(&b, "aetherstack_router_cpu_goroutines %d\n", runtime.NumGoroutine())

	fmt.Fprintf(&b, "# HELP aetherstack_router_interactive_queue_depth Current interactive requests (running or waiting) that preempt RLVR leases.\n")
	fmt.Fprintf(&b, "# TYPE aetherstack_router_interactive_queue_depth gauge\n")
	fmt.Fprintf(&b, "aetherstack_router_interactive_queue_depth %d\n", r.interactiveQueueDepth.Load())

	fmt.Fprintf(&b, "# HELP aetherstack_router_inflight_interactive Current live in-flight interactive proxy requests executing at upstream workers.\n")
	fmt.Fprintf(&b, "# TYPE aetherstack_router_inflight_interactive gauge\n")
	fmt.Fprintf(&b, "aetherstack_router_inflight_interactive %d\n", r.inFlightInteractive.Load())

	b.WriteString(r.chatProxy.metrics())

	return b.String()
}

// Handler returns the http.Handler wiring /healthz, /readyz, /metrics, /v1/route, /v1/rlvr/lease,
// /v1/chat/completions, and /v1/shadow/summary with W3C traceparent propagation.
func (r *Router) Handler() http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /healthz", r.handleHealthz)
	mux.HandleFunc("GET /readyz", r.handleReadyz)
	mux.HandleFunc("GET /metrics", r.handleMetrics)
	mux.HandleFunc("POST /v1/route", r.handleRoute)
	mux.HandleFunc("POST /v1/rlvr/lease", r.handleRLVRLease)
	mux.HandleFunc("POST /v1/chat/completions", r.handleChatCompletions)
	mux.HandleFunc("GET /v1/shadow/summary", r.handleShadowSummary)
	return http.HandlerFunc(func(w http.ResponseWriter, req *http.Request) {
		tc := resolveTraceContext(req)
		w.Header().Set(traceIDHeader, tc.TraceID)
		req = req.WithContext(withTraceContext(req.Context(), tc))

		if strings.HasPrefix(req.URL.Path, "/v1/") {
			expectedToken := r.serviceToken
			if req.URL.Path == "/v1/chat/completions" && r.teamMode {
				expectedToken = r.chatServiceToken
			}
			if r.teamMode && expectedToken == "" {
				writeChatError(w, http.StatusServiceUnavailable, "service_auth_unconfigured", "team router credentials are not configured")
				return
			}
			if expectedToken != "" {
				supplied := req.Header.Get("X-AetherStack-Service-Token")
				if len(supplied) != len(expectedToken) || subtle.ConstantTimeCompare([]byte(supplied), []byte(expectedToken)) != 1 {
					writeChatError(w, http.StatusUnauthorized, "service_auth_required", "valid service authentication is required")
					return
				}
			}
			if req.URL.Path == "/v1/chat/completions" && r.teamMode {
				namespace, err := r.assertionVerifier.VerifyClaims(req.Header.Get("X-AetherStack-Tenant-Assertion"))
				if err != nil {
					writeChatError(w, http.StatusUnauthorized, "tenant_assertion_required_or_invalid", "a valid router-audience tenant assertion is required")
					return
				}
				req = req.WithContext(context.WithValue(req.Context(), tenantNamespaceContextKey{}, namespace))
			}
		}
		mux.ServeHTTP(w, req)
	})
}

func (r *Router) handleChatCompletions(w http.ResponseWriter, req *http.Request) {
	r.chatProxy.ServeHTTP(r, w, req)
}

func (r *Router) handleShadowSummary(w http.ResponseWriter, _ *http.Request) {
	w.Header().Set("Content-Type", "application/json")
	w.Header().Set("Cache-Control", "no-store")
	_ = json.NewEncoder(w).Encode(r.chatProxy.ShadowSummary())
}

func (r *Router) handleHealthz(w http.ResponseWriter, _ *http.Request) {
	w.Header().Set("Content-Type", "application/json")
	_ = json.NewEncoder(w).Encode(map[string]any{
		"status":                "ok",
		"go_version":            runtime.Version(),
		"gomaxprocs":            runtime.GOMAXPROCS(0),
		"prefill_workers":       len(r.prefillWorkers),
		"decode_workers":        len(r.decodeWorkers),
		"rdma_gbps":             r.defaultRDMA,
		"chat_proxy_configured": r.chatProxy.configuredWorkers() > 0,
		"chat_proxy_workers":    r.chatProxy.configuredWorkers(),
		"chat_healthy_workers":  r.chatProxy.healthyWorkers(),
	})
}

func (r *Router) handleReadyz(w http.ResponseWriter, _ *http.Request) {
	type readyzResponse struct {
		Status   string `json:"status"`
		Draining bool   `json:"draining"`
		Service  string `json:"service"`
	}
	w.Header().Set("Content-Type", "application/json")
	if r.IsDraining() {
		w.WriteHeader(http.StatusServiceUnavailable)
		_ = json.NewEncoder(w).Encode(readyzResponse{
			Status:   "draining",
			Draining: true,
			Service:  "aetherstack-router-go",
		})
		return
	}
	w.WriteHeader(http.StatusOK)
	_ = json.NewEncoder(w).Encode(readyzResponse{
		Status:   "ready",
		Draining: false,
		Service:  "aetherstack-router-go",
	})
}

func (r *Router) handleMetrics(w http.ResponseWriter, _ *http.Request) {
	w.Header().Set("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
	_, _ = w.Write([]byte(r.MetricsText()))
}

func (r *Router) handleRoute(w http.ResponseWriter, req *http.Request) {
	var payload RouteRequest
	if err := json.NewDecoder(req.Body).Decode(&payload); err != nil {
		http.Error(w, fmt.Sprintf("invalid JSON body: %v", err), http.StatusBadRequest)
		return
	}
	decision := r.Route(payload)
	w.Header().Set("Content-Type", "application/json")
	_ = json.NewEncoder(w).Encode(decision)
}

func (r *Router) handleRLVRLease(w http.ResponseWriter, req *http.Request) {
	var payload RLVRLeaseRequest
	if req.Body != nil && req.ContentLength != 0 {
		if err := json.NewDecoder(req.Body).Decode(&payload); err != nil {
			http.Error(w, fmt.Sprintf("invalid JSON body: %v", err), http.StatusBadRequest)
			return
		}
	}
	decision := r.RouteRLVR(payload)
	w.Header().Set("Content-Type", "application/json")
	_ = json.NewEncoder(w).Encode(decision)
}
