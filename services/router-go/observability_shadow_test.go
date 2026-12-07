package main

import (
	"bufio"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"
)

func TestW3CTraceparentPreservedAndForwardedToAllHops(t *testing.T) {
	const (
		incomingTraceID = "4bf92f3577b34da6a3ce929d0e0e4736"
		incomingSpanID  = "00f067aa0ba902b7"
	)
	incomingTP := fmt.Sprintf("00-%s-%s-01", incomingTraceID, incomingSpanID)

	guardrailsTP := make(chan string, 2)
	decodeTP := make(chan string, 2)
	shadowTP := make(chan string, 2)

	guardrails := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, req *http.Request) {
		guardrailsTP <- req.Header.Get("traceparent")
		w.Header().Set("Content-Type", "application/json")
		_ = json.NewEncoder(w).Encode(GuardrailDecision{Allowed: true, LatencyUs: 10.0})
	}))
	defer guardrails.Close()

	decode := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, req *http.Request) {
		decodeTP <- req.Header.Get("traceparent")
		w.Header().Set("Content-Type", "application/json")
		_, _ = io.WriteString(w, `{"id":"chatcmpl-trace","choices":[],"usage":{"prompt_tokens":5,"completion_tokens":3}}`)
	}))
	defer decode.Close()

	shadow := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, req *http.Request) {
		shadowTP <- req.Header.Get("traceparent")
		w.Header().Set("Content-Type", "application/json")
		_, _ = io.WriteString(w, `{"id":"chatcmpl-shadow","choices":[],"usage":{"prompt_tokens":5,"completion_tokens":3}}`)
	}))
	defer shadow.Close()

	router := NewRouter(Config{
		DecodeURLs:        []string{decode.URL},
		GuardrailsURL:     guardrails.URL,
		ShadowURL:         shadow.URL,
		ShadowSampleRate:  1.0,
		ShadowMaxInFlight: 4,
	})
	srv := httptest.NewServer(router.Handler())
	defer srv.Close()

	// 1. Valid incoming traceparent -> preserve trace-id, mint fresh child span-id.
	req, _ := http.NewRequest(http.MethodPost, srv.URL+"/v1/chat/completions", strings.NewReader(`{"model":"test","messages":[{"role":"user","content":"trace test"}]}`))
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("traceparent", incomingTP)

	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		t.Fatalf("request failed: %v", err)
	}
	_, _ = io.ReadAll(resp.Body)
	resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		t.Fatalf("expected 200, got %d", resp.StatusCode)
	}
	if got := resp.Header.Get("X-AetherStack-Trace-Id"); got != incomingTraceID {
		t.Fatalf("expected X-AetherStack-Trace-Id=%q, got %q", incomingTraceID, got)
	}

	assertHop := func(name string, ch <-chan string) {
		t.Helper()
		select {
		case tp := <-ch:
			tid, sid, ok := parseTraceparent(tp)
			if !ok {
				t.Fatalf("%s received invalid traceparent %q", name, tp)
			}
			if tid != incomingTraceID {
				t.Fatalf("%s trace-id mismatch: want %s, got %s", name, incomingTraceID, tid)
			}
			if sid == incomingSpanID {
				t.Fatalf("%s reused parent span-id %s instead of generating a child span", name, sid)
			}
		case <-time.After(2 * time.Second):
			t.Fatalf("%s did not receive traceparent in time", name)
		}
	}
	assertHop("guardrails", guardrailsTP)
	assertHop("decode", decodeTP)
	assertHop("shadow", shadowTP)

	// 2. Invalid/missing traceparent -> generate fresh valid traceparent & echo X-AetherStack-Trace-Id.
	req2, _ := http.NewRequest(http.MethodPost, srv.URL+"/v1/chat/completions", strings.NewReader(`{"model":"test","messages":[{"role":"user","content":"fresh trace"}]}`))
	req2.Header.Set("Content-Type", "application/json")
	req2.Header.Set("traceparent", "00-00000000000000000000000000000000-0000000000000000-01")

	resp2, err := http.DefaultClient.Do(req2)
	if err != nil {
		t.Fatalf("second request failed: %v", err)
	}
	_, _ = io.ReadAll(resp2.Body)
	resp2.Body.Close()

	generatedTraceID := resp2.Header.Get("X-AetherStack-Trace-Id")
	if !isLowerHexNonZero(generatedTraceID, 32) {
		t.Fatalf("expected valid 32-hex generated trace-id, got %q", generatedTraceID)
	}
	if generatedTraceID == incomingTraceID {
		t.Fatalf("expected fresh trace-id distinct from prior trace")
	}
	for _, hop := range []struct {
		name string
		ch   <-chan string
	}{
		{"guardrails", guardrailsTP},
		{"decode", decodeTP},
		{"shadow", shadowTP},
	} {
		select {
		case tp := <-hop.ch:
			tid, _, ok := parseTraceparent(tp)
			if !ok || tid != generatedTraceID {
				t.Fatalf("%s received unexpected traceparent %q (want trace-id %s)", hop.name, tp, generatedTraceID)
			}
		case <-time.After(2 * time.Second):
			t.Fatalf("%s did not receive generated traceparent", hop.name)
		}
	}
}

func TestSSEStreamingZeroBufferedFlushingAndTokenTTFTAccounting(t *testing.T) {
	firstChunkSent := make(chan struct{})
	allowSecondChunk := make(chan struct{})

	sseUpstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, req *http.Request) {
		body, _ := io.ReadAll(req.Body)
		if strings.Contains(string(body), "with_usage") {
			w.Header().Set("Content-Type", "text/event-stream")
			w.WriteHeader(http.StatusOK)
			_, _ = io.WriteString(w, "data: {\"choices\":[{\"delta\":{\"content\":\"hi\"}}]}\n\n")
			w.(http.Flusher).Flush()
			_, _ = io.WriteString(w, "data: {\"choices\":[],\"usage\":{\"prompt_tokens\":12,\"completion_tokens\":7}}\n\n")
			_, _ = io.WriteString(w, "data: [DONE]\n\n")
			w.(http.Flusher).Flush()
			return
		}
		if strings.Contains(string(body), "non_stream_json") {
			w.Header().Set("Content-Type", "application/json")
			w.WriteHeader(http.StatusOK)
			_, _ = io.WriteString(w, `{"id":"chatcmpl-json","choices":[{"message":{"role":"assistant","content":"done"}}],"usage":{"prompt_tokens":20,"completion_tokens":15}}`)
			return
		}

		// Multi-chunk SSE stream without usage block, with explicit flush gate to prove zero buffering.
		w.Header().Set("Content-Type", "text/event-stream")
		w.WriteHeader(http.StatusOK)
		time.Sleep(5 * time.Millisecond)
		_, _ = io.WriteString(w, "data: {\"choices\":[{\"delta\":{\"content\":\"Hello\"}}]}\n\n")
		w.(http.Flusher).Flush()
		close(firstChunkSent)

		select {
		case <-allowSecondChunk:
		case <-req.Context().Done():
			return
		}
		time.Sleep(5 * time.Millisecond)
		_, _ = io.WriteString(w, "data: {\"choices\":[{\"delta\":{\"content\":\" world\"}}]}\n\n")
		w.(http.Flusher).Flush()
		_, _ = io.WriteString(w, "data: {\"choices\":[{\"delta\":{\"content\":\"!\"}}]}\n\n")
		_, _ = io.WriteString(w, "data: {\"choices\":[{\"delta\":{\"content\":\"\"}}]}\n\n")
		_, _ = io.WriteString(w, "data: [DONE]\n\n")
		w.(http.Flusher).Flush()
	}))
	defer sseUpstream.Close()

	router := NewRouter(Config{DecodeURLs: []string{sseUpstream.URL}})
	srv := httptest.NewServer(router.Handler())
	defer srv.Close()

	// 1. Streaming SSE without usage -> verify chunk 1 arrives BEFORE chunk 2 is released (zero-buffered).
	resp, err := http.Post(srv.URL+"/v1/chat/completions", "application/json", strings.NewReader(`{"model":"test","stream":true,"messages":[{"role":"user","content":"stream"}]}`))
	if err != nil {
		t.Fatalf("SSE request failed: %v", err)
	}
	defer resp.Body.Close()

	reader := bufio.NewReader(resp.Body)
	firstLineCh := make(chan string, 1)
	go func() {
		line, _ := reader.ReadString('\n')
		firstLineCh <- line
	}()

	select {
	case <-firstChunkSent:
	case <-time.After(2 * time.Second):
		t.Fatal("upstream never sent first SSE chunk")
	}

	select {
	case line := <-firstLineCh:
		if !strings.Contains(line, "Hello") {
			t.Fatalf("expected first streamed SSE chunk to contain 'Hello', got %q", line)
		}
	case <-time.After(2 * time.Second):
		t.Fatal("client did not receive first SSE chunk while second chunk was blocked (proxy buffered!)")
	}

	close(allowSecondChunk)
	rest, _ := io.ReadAll(reader)
	if !strings.Contains(string(rest), "world") {
		t.Fatalf("expected remaining SSE chunks, got %q", string(rest))
	}

	// Wait briefly for handler post-ServeHTTP accounting to finish.
	deadline := time.Now().Add(time.Second)
	for router.chatProxy.streamedTokensTotal.Load() < 3 && time.Now().Before(deadline) {
		time.Sleep(time.Millisecond)
	}
	metrics := parsePrometheusText(router.MetricsText())
	if metrics["aetherstack_router_streamed_tokens_total"] != 3 {
		t.Fatalf("expected 3 streamed delta chunks, got %v", metrics["aetherstack_router_streamed_tokens_total"])
	}
	if metrics["aetherstack_router_ttft_ms_count"] != 1 {
		t.Fatalf("expected ttft_ms_count=1, got %v", metrics["aetherstack_router_ttft_ms_count"])
	}
	if metrics["aetherstack_router_ttft_ms_sum"] <= 0 {
		t.Fatalf("expected ttft_ms_sum > 0, got %v", metrics["aetherstack_router_ttft_ms_sum"])
	}

	// 2. SSE stream with explicit usage.completion_tokens=7 -> should override delta chunk count (1).
	resp2, err := http.Post(srv.URL+"/v1/chat/completions", "application/json", strings.NewReader(`{"model":"test","stream":true,"messages":[{"role":"user","content":"with_usage"}]}`))
	if err != nil {
		t.Fatalf("SSE with usage failed: %v", err)
	}
	_, _ = io.ReadAll(resp2.Body)
	resp2.Body.Close()

	// 3. Non-streaming JSON with usage.completion_tokens=15.
	resp3, err := http.Post(srv.URL+"/v1/chat/completions", "application/json", strings.NewReader(`{"model":"test","messages":[{"role":"user","content":"non_stream_json"}]}`))
	if err != nil {
		t.Fatalf("JSON request failed: %v", err)
	}
	_, _ = io.ReadAll(resp3.Body)
	resp3.Body.Close()

	deadline = time.Now().Add(time.Second)
	for router.chatProxy.ttftCount.Load() < 3 && time.Now().Before(deadline) {
		time.Sleep(time.Millisecond)
	}
	metrics = parsePrometheusText(router.MetricsText())
	if metrics["aetherstack_router_ttft_ms_count"] != 3 {
		t.Fatalf("expected ttft_ms_count=3, got %v", metrics["aetherstack_router_ttft_ms_count"])
	}
	// 3 (delta chunks) + 7 (SSE usage) + 15 (JSON usage) = 25 tokens
	if metrics["aetherstack_router_streamed_tokens_total"] != 25 {
		t.Fatalf("expected streamed_tokens_total=25, got %v", metrics["aetherstack_router_streamed_tokens_total"])
	}
}

func TestShadowMirrorHeaderStrippingSemaphoreDropDivergenceAndAuthSummary(t *testing.T) {
	serviceToken := strings.Repeat("k", 40)

	primary := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, req *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		w.WriteHeader(http.StatusOK)
		_, _ = io.WriteString(w, `{"id":"primary","choices":[],"usage":{"prompt_tokens":10,"completion_tokens":4}}`)
	}))
	defer primary.Close()

	shadowEntered := make(chan struct{}, 8)
	shadowRelease := make(chan struct{})
	var shadowCalls atomic.Int32
	var leakedHeaders sync.Map

	shadow := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, req *http.Request) {
		callNum := shadowCalls.Add(1)
		for _, forbidden := range []string{
			"Authorization",
			"X-AetherStack-Service-Token",
			"X-AetherStack-Tenant-Assertion",
			"X-Tenant-ID",
			"Cookie",
		} {
			if val := req.Header.Get(forbidden); val != "" {
				leakedHeaders.Store(forbidden, val)
			}
		}
		shadowEntered <- struct{}{}
		<-shadowRelease
		w.Header().Set("Content-Type", "application/json")
		if callNum == 1 {
			// Divergent token count (2 vs primary's 4).
			w.WriteHeader(http.StatusOK)
			_, _ = io.WriteString(w, `{"id":"shadow-1","choices":[],"usage":{"prompt_tokens":10,"completion_tokens":2}}`)
			return
		}
		w.WriteHeader(http.StatusInternalServerError)
		_, _ = io.WriteString(w, `{"error":"shadow_boom"}`)
	}))
	defer shadow.Close()

	router := NewRouter(Config{
		DecodeURLs:        []string{primary.URL},
		ServiceToken:      serviceToken,
		ShadowURL:         shadow.URL,
		ShadowSampleRate:  1.0,
		ShadowMaxInFlight: 1, // Strict semaphore cap of 1
	})
	srv := httptest.NewServer(router.Handler())
	defer srv.Close()

	sendChat := func() {
		t.Helper()
		req, _ := http.NewRequest(http.MethodPost, srv.URL+"/v1/chat/completions", strings.NewReader(`{"model":"test","messages":[{"role":"user","content":"shadow me"}]}`))
		req.Header.Set("Content-Type", "application/json")
		req.Header.Set("X-AetherStack-Service-Token", serviceToken)
		req.Header.Set("Authorization", "Bearer super-secret-caller-token")
		req.Header.Set("X-AetherStack-Tenant-Assertion", "signed-tenant-assertion")
		req.Header.Set("X-Tenant-ID", "tenant-secret")
		req.Header.Set("Cookie", "session=secret-cookie")

		start := time.Now()
		resp, err := http.DefaultClient.Do(req)
		if err != nil {
			t.Fatalf("primary chat failed: %v", err)
		}
		_, _ = io.ReadAll(resp.Body)
		resp.Body.Close()
		if resp.StatusCode != http.StatusOK {
			t.Fatalf("expected primary 200, got %d", resp.StatusCode)
		}
		if elapsed := time.Since(start); elapsed > 500*time.Millisecond {
			t.Fatalf("primary request was blocked by slow shadow (%v)", elapsed)
		}
	}

	// Request 1 occupies the single shadow semaphore slot and blocks inside shadow server.
	sendChat()
	select {
	case <-shadowEntered:
	case <-time.After(2 * time.Second):
		t.Fatal("first shadow request did not reach shadow server")
	}

	// Requests 2 and 3 must complete immediately without blocking primary, dropping shadow because semaphore is full.
	sendChat()
	sendChat()

	// Release shadow slot and wait for the 1st shadow comparison to land in the ring buffer.
	close(shadowRelease)
	deadline := time.Now().Add(2 * time.Second)
	for router.chatProxy.ShadowSummary().InFlight > 0 && time.Now().Before(deadline) {
		time.Sleep(time.Millisecond)
	}
	for len(router.chatProxy.ShadowSummary().Comparisons) < 1 && time.Now().Before(deadline) {
		time.Sleep(time.Millisecond)
	}

	// Check no sensitive headers leaked to shadow.
	leakedHeaders.Range(func(k, v any) bool {
		t.Errorf("sensitive header %s leaked to shadow upstream: %v", k, v)
		return true
	})

	// Send one more request now that shadowRelease is closed -> hits shadow call #2 (HTTP 500 divergence).
	sendChat()
	deadline = time.Now().Add(2 * time.Second)
	for len(router.chatProxy.ShadowSummary().Comparisons) < 2 && time.Now().Before(deadline) {
		time.Sleep(time.Millisecond)
	}

	// Verify /v1/shadow/summary requires service token auth (same as /v1/route).
	unauthResp, err := http.Get(srv.URL + "/v1/shadow/summary")
	if err != nil {
		t.Fatalf("unauth summary request failed: %v", err)
	}
	unauthResp.Body.Close()
	if unauthResp.StatusCode != http.StatusUnauthorized {
		t.Fatalf("expected 401 on /v1/shadow/summary without service token, got %d", unauthResp.StatusCode)
	}

	// Fetch authenticated /v1/shadow/summary.
	sumReq, _ := http.NewRequest(http.MethodGet, srv.URL+"/v1/shadow/summary", nil)
	sumReq.Header.Set("X-AetherStack-Service-Token", serviceToken)
	sumResp, err := http.DefaultClient.Do(sumReq)
	if err != nil {
		t.Fatalf("auth summary request failed: %v", err)
	}
	defer sumResp.Body.Close()
	if sumResp.StatusCode != http.StatusOK {
		t.Fatalf("expected 200 on authorized /v1/shadow/summary, got %d", sumResp.StatusCode)
	}

	var summary ShadowSummary
	if err := json.NewDecoder(sumResp.Body).Decode(&summary); err != nil {
		t.Fatalf("decode shadow summary failed: %v", err)
	}
	if !summary.Enabled || summary.MaxInFlight != 1 || summary.RingCapacity != defaultShadowRingSize {
		t.Fatalf("unexpected shadow summary metadata: %+v", summary)
	}
	if summary.TotalShadowed != 2 {
		t.Fatalf("expected TotalShadowed=2, got %d", summary.TotalShadowed)
	}
	if summary.TotalDropped != 2 {
		t.Fatalf("expected TotalDropped=2 (dropped while semaphore full), got %d", summary.TotalDropped)
	}
	if summary.TotalDivergences != 2 {
		t.Fatalf("expected TotalDivergences=2, got %d", summary.TotalDivergences)
	}
	if len(summary.Comparisons) != 2 {
		t.Fatalf("expected 2 comparisons in ring buffer, got %d", len(summary.Comparisons))
	}
	if !summary.Comparisons[0].Diverged || summary.Comparisons[0].TokenDelta != -2 {
		t.Fatalf("expected token divergence in comparison[0], got %+v", summary.Comparisons[0])
	}
	if !summary.Comparisons[1].Diverged || summary.Comparisons[1].Shadow.StatusCode != http.StatusInternalServerError {
		t.Fatalf("expected HTTP 500 divergence in comparison[1], got %+v", summary.Comparisons[1])
	}

	// Verify Prometheus shadow metrics.
	metrics := parsePrometheusText(router.MetricsText())
	if metrics["aetherstack_router_shadow_requests_total"] != 2 {
		t.Fatalf("expected aetherstack_router_shadow_requests_total=2, got %v", metrics["aetherstack_router_shadow_requests_total"])
	}
	if metrics["aetherstack_router_shadow_divergences_total"] != 2 {
		t.Fatalf("expected aetherstack_router_shadow_divergences_total=2, got %v", metrics["aetherstack_router_shadow_divergences_total"])
	}
}

func TestShadowRingBufferBoundedAndTPOTFormula(t *testing.T) {
	mirror, err := NewShadowMirror("http://127.0.0.1:9999", 1.0, 4, time.Second)
	if err != nil {
		t.Fatalf("NewShadowMirror failed: %v", err)
	}
	for i := 0; i < 125; i++ {
		mirror.recordComparison(
			fmt.Sprintf("trace-%03d", i),
			"/v1/chat/completions",
			ShadowOutcome{StatusCode: 200, LatencyMs: 10, CompletionTokens: 5},
			ShadowOutcome{StatusCode: 200, LatencyMs: 12, CompletionTokens: 5},
		)
	}
	summary := mirror.Summary()
	if len(summary.Comparisons) != defaultShadowRingSize {
		t.Fatalf("expected ring buffer capped at %d, got %d", defaultShadowRingSize, len(summary.Comparisons))
	}
	if summary.Comparisons[0].TraceID != "trace-025" || summary.Comparisons[defaultShadowRingSize-1].TraceID != "trace-124" {
		t.Fatalf("unexpected ring buffer ordering: first=%s last=%s",
			summary.Comparisons[0].TraceID, summary.Comparisons[defaultShadowRingSize-1].TraceID)
	}
	if summary.TotalDivergences != 0 {
		t.Fatalf("expected 0 divergences for identical outcomes, got %d", summary.TotalDivergences)
	}

	// Verify TPOT formula: (total_ms - ttft_ms) / max(1, completion_tokens - 1)
	if got := computeTPOTMs(50.0, 10.0, 5, true); got != 10.0 {
		t.Fatalf("expected TPOT=10.0ms for (50-10)/(5-1), got %v", got)
	}
	if got := computeTPOTMs(50.0, 10.0, 1, true); got != 0.0 {
		t.Fatalf("expected TPOT=0 for single token, got %v", got)
	}
}

func TestShadowConcurrentNoRace(t *testing.T) {
	primary := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		_, _ = io.WriteString(w, `{"id":"p","choices":[],"usage":{"prompt_tokens":8,"completion_tokens":6}}`)
	}))
	defer primary.Close()

	shadow := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		w.Header().Set("Content-Type", "text/event-stream")
		w.WriteHeader(http.StatusOK)
		_, _ = io.WriteString(w, "data: {\"choices\":[{\"delta\":{\"content\":\"a\"}}]}\n\n")
		_, _ = io.WriteString(w, "data: {\"choices\":[{\"delta\":{\"content\":\"b\"}}]}\n\n")
		_, _ = io.WriteString(w, "data: [DONE]\n\n")
	}))
	defer shadow.Close()

	router := NewRouter(Config{
		DecodeURLs:        []string{primary.URL},
		ShadowURL:         shadow.URL,
		ShadowSampleRate:  1.0,
		ShadowMaxInFlight: 4,
	})
	srv := httptest.NewServer(router.Handler())
	defer srv.Close()

	var wg sync.WaitGroup
	for i := 0; i < 16; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			resp, err := http.Post(srv.URL+"/v1/chat/completions", "application/json", strings.NewReader(`{"model":"test","messages":[{"role":"user","content":"race check"}]}`))
			if err != nil {
				t.Errorf("chat failed: %v", err)
				return
			}
			_, _ = io.ReadAll(resp.Body)
			resp.Body.Close()

			sResp, err := http.Get(srv.URL + "/v1/shadow/summary")
			if err == nil {
				_, _ = io.ReadAll(sResp.Body)
				sResp.Body.Close()
			}
			mResp, err := http.Get(srv.URL + "/metrics")
			if err == nil {
				_, _ = io.ReadAll(mResp.Body)
				mResp.Body.Close()
			}
		}()
	}
	wg.Wait()

	deadline := time.Now().Add(2 * time.Second)
	for router.chatProxy.ShadowSummary().InFlight > 0 && time.Now().Before(deadline) {
		time.Sleep(time.Millisecond)
	}
}
