package main

import (
	"bytes"
	"encoding/json"
	"fmt"
	"io"
	"math"
	"net/http"
	"net/http/httptest"
	"os"
	"runtime"
	"sort"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"
)

func TestPrefixAffinityLongestMatch(t *testing.T) {
	r := NewRouter(Config{PrefillWorkers: 4, DecodeWorkers: 4, RDMAGbps: 400})

	// First request with system + doc1 prefix -> miss, records affinity
	d1 := r.Route(RouteRequest{
		RequestID:    "req-1",
		PromptTokens: 2048,
		RDMALinkGbps: 400,
		PrefillMsEst: 60,
		PrefixHashes: []string{"sys_v1", "doc_alpha", "turn_1"},
	})
	if d1.PrefixHit {
		t.Fatalf("expected prefix miss on cold cache, got hit")
	}
	if d1.Mode != "disaggregated" {
		t.Fatalf("expected disaggregated mode, got %s (%s)", d1.Mode, d1.Reason)
	}

	// Second request sharing ["sys_v1", "doc_alpha"] with a new turn -> longest-prefix hit to same decode worker
	d2 := r.Route(RouteRequest{
		RequestID:    "req-2",
		PromptTokens: 2048,
		RDMALinkGbps: 400,
		PrefillMsEst: 60,
		PrefixHashes: []string{"sys_v1", "doc_alpha", "turn_2"},
	})
	if !d2.PrefixHit {
		t.Fatalf("expected longest-prefix hit on shared sys_v1/doc_alpha")
	}
	if d2.MatchedPrefixLen != 2 {
		t.Fatalf("expected matched_prefix_len=2, got %d", d2.MatchedPrefixLen)
	}
	if d2.DecodeWorker != d1.DecodeWorker {
		t.Fatalf("expected decode worker affinity %s, got %s", d1.DecodeWorker, d2.DecodeWorker)
	}

	// Exact match via shorthand "/" delimited prefix_hash
	d3 := r.Route(RouteRequest{
		RequestID:    "req-3",
		PromptTokens: 2048,
		RDMALinkGbps: 400,
		PrefillMsEst: 60,
		PrefixHash:   "sys_v1/doc_alpha/turn_2",
	})
	if !d3.PrefixHit || d3.MatchedPrefixLen != 3 || d3.DecodeWorker != d1.DecodeWorker {
		t.Fatalf("expected full depth=3 hit on %s, got hit=%v len=%d worker=%s",
			d1.DecodeWorker, d3.PrefixHit, d3.MatchedPrefixLen, d3.DecodeWorker)
	}
}

func TestServiceTokenProtectsRouterAPIButNotHealthOrMetrics(t *testing.T) {
	r := NewRouter(Config{PrefillWorkers: 1, DecodeWorkers: 1, ServiceToken: strings.Repeat("s", 48)})
	srv := httptest.NewServer(r.Handler())
	defer srv.Close()

	for _, path := range []string{"/v1/route", "/v1/rlvr/lease"} {
		request, _ := http.NewRequest(http.MethodPost, srv.URL+path, strings.NewReader(`{}`))
		response, err := http.DefaultClient.Do(request)
		if err != nil {
			t.Fatal(err)
		}
		response.Body.Close()
		if response.StatusCode != http.StatusUnauthorized {
			t.Fatalf("%s without a service token returned %d", path, response.StatusCode)
		}
	}
	for _, path := range []string{"/healthz", "/metrics"} {
		response, err := http.Get(srv.URL + path)
		if err != nil {
			t.Fatal(err)
		}
		response.Body.Close()
		if response.StatusCode != http.StatusOK {
			t.Fatalf("public probe %s returned %d", path, response.StatusCode)
		}
	}
	request, _ := http.NewRequest(http.MethodPost, srv.URL+"/v1/rlvr/lease", strings.NewReader(`{}`))
	request.Header.Set("X-AetherStack-Service-Token", strings.Repeat("s", 48))
	response, err := http.DefaultClient.Do(request)
	if err != nil {
		t.Fatal(err)
	}
	response.Body.Close()
	if response.StatusCode != http.StatusOK {
		t.Fatalf("authorized route returned %d", response.StatusCode)
	}
}

func TestDisaggregationGateAndAutoCollapse(t *testing.T) {
	r := NewRouter(Config{PrefillWorkers: 4, DecodeWorkers: 4, RDMAGbps: 400})

	// Case 1: Long prompt + 400 Gbps RDMA + KV transfer < 0.25 * prefill_ms -> disaggregated
	// 4096 tokens * 245760 B = 1.0066 GB; at 400 Gbps (50 GB/s) = 20.13 ms < 0.25 * 120 ms (30 ms)
	dDisagg := r.Route(RouteRequest{
		RequestID:    "disagg-ok",
		PromptTokens: 4096,
		RDMALinkGbps: 400,
		PrefillMsEst: 120,
	})
	if dDisagg.Mode != "disaggregated" || !dDisagg.RDMAHandoff {
		t.Fatalf("expected disaggregated with RDMA handoff, got mode=%s handoff=%v reason=%s",
			dDisagg.Mode, dDisagg.RDMAHandoff, dDisagg.Reason)
	}
	if !strings.HasPrefix(dDisagg.PrefillWorker, "prefill-") || !strings.HasPrefix(dDisagg.DecodeWorker, "decode-") {
		t.Fatalf("unexpected worker assignment: prefill=%s decode=%s", dDisagg.PrefillWorker, dDisagg.DecodeWorker)
	}

	// Case 2: 10G Ethernet cliff (lab06) -> auto-collapses to colocated
	d10G := r.Route(RouteRequest{
		RequestID:    "eth-10g-cliff",
		PromptTokens: 16384,
		RDMALinkGbps: 10,
		PrefillMsEst: 320,
	})
	if d10G.Mode != "colocated" || d10G.RDMAHandoff {
		t.Fatalf("expected 10G Ethernet auto-collapse to colocated, got mode=%s handoff=%v",
			d10G.Mode, d10G.RDMAHandoff)
	}
	if d10G.PrefillWorker != d10G.DecodeWorker {
		t.Fatalf("colocated mode must use same worker for prefill & decode, got %s vs %s",
			d10G.PrefillWorker, d10G.DecodeWorker)
	}

	// Case 3: Short prompt (< 128 tokens) even on 400 Gbps RDMA -> auto-collapses to colocated
	dShort := r.Route(RouteRequest{
		RequestID:    "short-prompt",
		PromptTokens: 64,
		RDMALinkGbps: 400,
		PrefillMsEst: 10,
	})
	if dShort.Mode != "colocated" || dShort.RDMAHandoff {
		t.Fatalf("expected short prompt auto-collapse to colocated, got mode=%s reason=%s",
			dShort.Mode, dShort.Reason)
	}

	// Case 4: rdma_link_gbps >= 100 and prompt_tokens >= 128, but RDMA transfer >= 0.25 * prefill_ms_est
	// 16384 tokens at 100 Gbps (12.5 GB/s) -> 322.12 ms >= 0.25 * 320 ms (80 ms) -> colocated
	dSlowRatio := r.Route(RouteRequest{
		RequestID:    "rdma-ratio-exceeded",
		PromptTokens: 16384,
		RDMALinkGbps: 100,
		PrefillMsEst: 320,
	})
	if dSlowRatio.Mode != "colocated" || dSlowRatio.RDMAHandoff {
		t.Fatalf("expected auto-collapse when rdma_transfer >= 0.25*prefill_ms, got mode=%s transfer=%.2fms",
			dSlowRatio.Mode, dSlowRatio.EstRDMATransferMs)
	}
}

func TestRLVROffPeakLeasingAndPreemption(t *testing.T) {
	r := NewRouter(Config{PrefillWorkers: 2, DecodeWorkers: 2, RDMAGbps: 400})

	// Interactive queue == 0 -> RLVR rollout admitted on idle decode worker
	l1 := r.RouteRLVR(RLVRLeaseRequest{RolloutID: "rlvr-1", BatchSize: 8})
	if !l1.Admitted || l1.Preempted || l1.WorkerID == "" {
		t.Fatalf("expected RLVR lease admission off-peak, got %+v", l1)
	}

	// Interactive traffic arrives -> immediately preempts & defers RLVR
	r.EnterInteractive()
	l2 := r.RouteRLVR(RLVRLeaseRequest{RolloutID: "rlvr-2", BatchSize: 8})
	if l2.Admitted || !l2.Preempted {
		t.Fatalf("expected RLVR preemption when interactive queue > 0, got %+v", l2)
	}
	for _, w := range r.decodeWorkers {
		if w.rlvrLeased.Load() != 0 {
			t.Fatalf("expected active RLVR leases cleared on preemption, worker %s still has %d",
				w.ID, w.rlvrLeased.Load())
		}
	}

	// Interactive traffic drains -> RLVR leasing resumes
	r.LeaveInteractive()
	l3 := r.RouteRLVR(RLVRLeaseRequest{RolloutID: "rlvr-3", BatchSize: 8})
	if !l3.Admitted || l3.Preempted {
		t.Fatalf("expected RLVR lease admission after interactive queue drains, got %+v", l3)
	}
}

func TestHTTPHandlersAndPrometheusMetrics(t *testing.T) {
	r := NewRouter(Config{PrefillWorkers: 4, DecodeWorkers: 4, RDMAGbps: 400})
	srv := httptest.NewServer(r.Handler())
	defer srv.Close()

	// 1. GET /healthz
	resp, err := http.Get(srv.URL + "/healthz")
	if err != nil {
		t.Fatalf("GET /healthz failed: %v", err)
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		t.Fatalf("expected 200 on /healthz, got %d", resp.StatusCode)
	}

	// 2. POST /v1/route (disaggregated + prefix miss, then prefix hit, then colocated)
	postRoute := func(req RouteRequest) RouteDecision {
		body, _ := json.Marshal(req)
		res, err := http.Post(srv.URL+"/v1/route", "application/json", bytes.NewReader(body))
		if err != nil {
			t.Fatalf("POST /v1/route failed: %v", err)
		}
		defer res.Body.Close()
		if res.StatusCode != http.StatusOK {
			t.Fatalf("expected 200 on /v1/route, got %d", res.StatusCode)
		}
		var dec RouteDecision
		if err := json.NewDecoder(res.Body).Decode(&dec); err != nil {
			t.Fatalf("decode RouteDecision failed: %v", err)
		}
		return dec
	}

	postRoute(RouteRequest{PromptTokens: 2048, RDMALinkGbps: 400, PrefillMsEst: 60, PrefixHashes: []string{"p1", "p2"}})
	postRoute(RouteRequest{PromptTokens: 2048, RDMALinkGbps: 400, PrefillMsEst: 60, PrefixHashes: []string{"p1", "p2"}})
	postRoute(RouteRequest{PromptTokens: 64, RDMALinkGbps: 10, PrefillMsEst: 10})

	// 3. POST /v1/rlvr/lease
	rlvrBody, _ := json.Marshal(RLVRLeaseRequest{RolloutID: "r-http-1", BatchSize: 4})
	rlvrResp, err := http.Post(srv.URL+"/v1/rlvr/lease", "application/json", bytes.NewReader(rlvrBody))
	if err != nil {
		t.Fatalf("POST /v1/rlvr/lease failed: %v", err)
	}
	defer rlvrResp.Body.Close()
	if rlvrResp.StatusCode != http.StatusOK {
		t.Fatalf("expected 200 on /v1/rlvr/lease, got %d", rlvrResp.StatusCode)
	}

	// 4. GET /metrics and parse Prometheus exposition text
	mResp, err := http.Get(srv.URL + "/metrics")
	if err != nil {
		t.Fatalf("GET /metrics failed: %v", err)
	}
	defer mResp.Body.Close()
	if mResp.StatusCode != http.StatusOK {
		t.Fatalf("expected 200 on /metrics, got %d", mResp.StatusCode)
	}
	raw, err := io.ReadAll(mResp.Body)
	if err != nil {
		t.Fatalf("read /metrics failed: %v", err)
	}

	parsed := parsePrometheusText(string(raw))
	required := map[string]float64{
		"aetherstack_router_requests_total":    3,
		"aetherstack_router_prefix_hits_total": 1,
		"aetherstack_router_disagg_total":      2,
		"aetherstack_router_colocated_total":   1,
		"aetherstack_router_rlvr_leased_total": 1,
	}
	for name, want := range required {
		got, ok := parsed[name]
		if !ok {
			t.Fatalf("missing Prometheus metric %q in:\n%s", name, string(raw))
		}
		if got != want {
			t.Fatalf("metric %s: got %.0f, want %.0f", name, got, want)
		}
	}
	for _, gauge := range []string{"aetherstack_router_p99_overhead_us", "aetherstack_router_cpu_goroutines"} {
		val, ok := parsed[gauge]
		if !ok {
			t.Fatalf("missing Prometheus gauge %q", gauge)
		}
		if val < 0 {
			t.Fatalf("gauge %s must be non-negative, got %f", gauge, val)
		}
	}
}

func parsePrometheusText(body string) map[string]float64 {
	out := make(map[string]float64)
	for _, line := range strings.Split(body, "\n") {
		line = strings.TrimSpace(line)
		if line == "" || strings.HasPrefix(line, "#") {
			continue
		}
		fields := strings.Fields(line)
		if len(fields) >= 2 {
			if v, err := strconv.ParseFloat(fields[1], 64); err == nil {
				out[fields[0]] = v
			}
		}
	}
	return out
}

func TestConcurrentRoutingNoRace(t *testing.T) {
	r := NewRouter(Config{PrefillWorkers: 4, DecodeWorkers: 4, RDMAGbps: 400})
	workers := runtime.GOMAXPROCS(0) * 4
	if workers < 8 {
		workers = 8
	}
	const perWorker = 500

	var wg sync.WaitGroup
	wg.Add(workers)
	for g := 0; g < workers; g++ {
		go func(id int) {
			defer wg.Done()
			for i := 0; i < perWorker; i++ {
				prefix := []string{fmt.Sprintf("sys_%d", i%8), fmt.Sprintf("doc_%d", i%32)}
				if i%10 == 0 {
					r.Route(RouteRequest{PromptTokens: 64, RDMALinkGbps: 10, PrefillMsEst: 10, PrefixHashes: prefix})
				} else {
					r.Route(RouteRequest{PromptTokens: 2048, RDMALinkGbps: 400, PrefillMsEst: 60, PrefixHashes: prefix})
				}
				if i%50 == 0 {
					r.RouteRLVR(RLVRLeaseRequest{RolloutID: fmt.Sprintf("rlvr-%d-%d", id, i)})
				}
				if i%100 == 0 {
					_ = r.MetricsText()
				}
			}
		}(g)
	}
	wg.Wait()

	wantReqs := uint64(workers * perWorker)
	if got := r.requestsTotal.Load(); got != wantReqs {
		t.Fatalf("expected %d total requests, got %d", wantReqs, got)
	}
}

func TestConcurrentThroughputMeasurement(t *testing.T) {
	const totalRequests = 20000
	cores := runtime.GOMAXPROCS(0)
	concurrency := cores * 8
	if concurrency < 16 {
		concurrency = 16
	}

	r := NewRouter(Config{PrefillWorkers: 4, DecodeWorkers: 4, RDMAGbps: 400})

	// Pre-build realistic mixed workload (75% disaggregated with shared prefix clusters, 25% short/10G colocated)
	requests := make([]RouteRequest, totalRequests)
	for i := 0; i < totalRequests; i++ {
		sysBucket := fmt.Sprintf("sys_%d", i%4)
		docBucket := fmt.Sprintf("doc_%d", i%64)
		turnBucket := fmt.Sprintf("turn_%d", i%256)
		if i%4 == 0 {
			requests[i] = RouteRequest{
				RequestID:    fmt.Sprintf("req-%d", i),
				PromptTokens: 96,
				RDMALinkGbps: 10,
				PrefillMsEst: 8,
				PrefixHashes: []string{sysBucket, docBucket},
			}
		} else {
			requests[i] = RouteRequest{
				RequestID:    fmt.Sprintf("req-%d", i),
				PromptTokens: 4096,
				RDMALinkGbps: 400,
				PrefillMsEst: 120,
				PrefixHashes: []string{sysBucket, docBucket, turnBucket},
			}
		}
	}

	overheadsNs := make([]int64, totalRequests)
	var idx atomic.Uint64
	var wg sync.WaitGroup
	wg.Add(concurrency)

	startAll := time.Now()
	for g := 0; g < concurrency; g++ {
		go func() {
			defer wg.Done()
			for {
				i := int(idx.Add(1) - 1)
				if i >= totalRequests {
					return
				}
				t0 := time.Now()
				r.Route(requests[i])
				overheadsNs[i] = time.Since(t0).Nanoseconds()
			}
		}()
	}
	wg.Wait()
	elapsedAll := time.Since(startAll)

	sort.Slice(overheadsNs, func(i, j int) bool { return overheadsNs[i] < overheadsNs[j] })
	p50Us := float64(overheadsNs[int(math.Ceil(0.50*float64(totalRequests)))-1]) / 1000.0
	p99Us := float64(overheadsNs[int(math.Ceil(0.99*float64(totalRequests)))-1]) / 1000.0
	rps := float64(totalRequests) / elapsedAll.Seconds()
	prefixHitRate := float64(r.prefixHitsTotal.Load()) / float64(totalRequests)

	t.Logf("20,000 concurrent routes across %d CPU cores (%d goroutines): %.1f req/s | p50=%.3f us | p99=%.3f us | prefix_hit_rate=%.4f",
		cores, concurrency, rps, p50Us, p99Us, prefixHitRate)

	if os.Getenv("WRITE_BENCH_RESULTS") == "1" {
		result := map[string]any{
			"benchmark":                    "concurrent_route_20k",
			"timestamp_utc":                time.Now().UTC().Format(time.RFC3339),
			"go_version":                   runtime.Version(),
			"cpu_cores":                    cores,
			"goroutines_spawned":           concurrency,
			"active_goroutines_at_end":     runtime.NumGoroutine(),
			"total_requests":               totalRequests,
			"elapsed_ms":                   math.Round(elapsedAll.Seconds()*1e6) / 1e3,
			"throughput_req_per_sec":       math.Round(rps*100) / 100,
			"p50_overhead_us":              math.Round(p50Us*1000) / 1000,
			"p99_overhead_us":              math.Round(p99Us*1000) / 1000,
			"prefix_hits":                  r.prefixHitsTotal.Load(),
			"prefix_hit_rate":              math.Round(prefixHitRate*10000) / 10000,
			"disaggregated_routes":         r.disaggTotal.Load(),
			"colocated_routes":             r.colocatedTotal.Load(),
			"gil_baseline_sglang21061_rps": 150.0,
			"speedup_vs_gil_baseline_x":    math.Round((rps/150.0)*100) / 100,
		}
		data, err := json.MarshalIndent(result, "", "  ")
		if err != nil {
			t.Fatalf("marshal bench_results.json: %v", err)
		}
		if err := os.WriteFile("bench_results.json", append(data, '\n'), 0o644); err != nil {
			t.Fatalf("write bench_results.json: %v", err)
		}
	}
}

func BenchmarkRouteConcurrent(b *testing.B) {
	r := NewRouter(Config{PrefillWorkers: 4, DecodeWorkers: 4, RDMAGbps: 400})
	// Warm common prefixes
	for i := 0; i < 64; i++ {
		r.Route(RouteRequest{
			PromptTokens: 4096,
			RDMALinkGbps: 400,
			PrefillMsEst: 120,
			PrefixHashes: []string{fmt.Sprintf("sys_%d", i%4), fmt.Sprintf("doc_%d", i)},
		})
	}

	var counter atomic.Uint64
	b.ResetTimer()
	b.RunParallel(func(pb *testing.PB) {
		for pb.Next() {
			i := counter.Add(1)
			r.Route(RouteRequest{
				PromptTokens: 4096,
				RDMALinkGbps: 400,
				PrefillMsEst: 120,
				PrefixHashes: []string{fmt.Sprintf("sys_%d", i%4), fmt.Sprintf("doc_%d", i%64)},
			})
		}
	})
}
