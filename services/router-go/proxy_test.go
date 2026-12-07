package main

import (
	"context"
	"crypto/sha256"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

func TestChatCompletionProxyStreamsAndPreemptsRLVR(t *testing.T) {
	started := make(chan struct{})
	release := make(chan struct{})
	upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, req *http.Request) {
		if req.URL.Path != "/v1/chat/completions" {
			t.Errorf("unexpected upstream path: %s", req.URL.Path)
		}
		w.Header().Set("Content-Type", "text/event-stream")
		w.WriteHeader(http.StatusOK)
		_, _ = io.WriteString(w, "data: first\n\n")
		w.(http.Flusher).Flush()
		close(started)
		select {
		case <-release:
		case <-req.Context().Done():
			return
		}
		_, _ = io.WriteString(w, "data: second\n\n")
	}))
	defer upstream.Close()

	router := NewRouter(Config{
		PrefillWorkers:  1,
		DecodeWorkers:   1,
		ChatUpstreams:   []string{upstream.URL},
		ChatMaxInFlight: 1,
		ChatMaxQueued:   1,
	})
	initialLease := router.RouteRLVR(RLVRLeaseRequest{RolloutID: "before-interactive"})
	if !initialLease.Admitted {
		t.Fatalf("expected initial off-peak lease: %+v", initialLease)
	}

	recorder := httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodPost, "/v1/chat/completions", strings.NewReader(`{"model":"fake","stream":true}`))
	done := make(chan struct{})
	go func() {
		router.Handler().ServeHTTP(recorder, request)
		close(done)
	}()

	select {
	case <-started:
	case <-time.After(2 * time.Second):
		t.Fatal("upstream did not receive chat request")
	}
	if got := router.InteractiveQueueDepth(); got != 1 {
		t.Fatalf("interactive queue should include active chat request, got %d", got)
	}
	preempted := router.RouteRLVR(RLVRLeaseRequest{RolloutID: "during-interactive"})
	if preempted.Admitted || !preempted.Preempted || preempted.InteractiveQueueDepth != 1 {
		t.Fatalf("interactive request did not preempt the RLVR lease: %+v", preempted)
	}
	metrics := router.MetricsText()
	if !strings.Contains(metrics, "aetherstack_router_chat_inflight 1") || !strings.Contains(metrics, "aetherstack_router_interactive_queue_depth 1") {
		t.Fatalf("live in-flight metrics missing during stream:\n%s", metrics)
	}

	close(release)
	select {
	case <-done:
	case <-time.After(2 * time.Second):
		t.Fatal("streaming proxy did not finish after upstream release")
	}
	if recorder.Code != http.StatusOK || recorder.Header().Get("Content-Type") != "text/event-stream" {
		t.Fatalf("unexpected streaming response: status=%d headers=%v", recorder.Code, recorder.Header())
	}
	if body := recorder.Body.String(); !strings.Contains(body, "data: first") || !strings.Contains(body, "data: second") {
		t.Fatalf("stream chunks were not preserved: %q", body)
	}
	if router.InteractiveQueueDepth() != 0 {
		t.Fatalf("interactive queue did not drain: %d", router.InteractiveQueueDepth())
	}
}

func TestChatProxyStripsRouterServiceTokenBeforeForwarding(t *testing.T) {
	forwarded := make(chan string, 1)
	upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, req *http.Request) {
		forwarded <- req.Header.Get("X-AetherStack-Service-Token")
		w.Header().Set("Content-Type", "application/json")
		_, _ = io.WriteString(w, `{"id":"chat-test","choices":[]}`)
	}))
	defer upstream.Close()

	router := NewRouter(Config{ChatUpstreams: []string{upstream.URL}, ServiceToken: strings.Repeat("r", 48)})
	server := httptest.NewServer(router.Handler())
	defer server.Close()
	request, _ := http.NewRequest(http.MethodPost, server.URL+"/v1/chat/completions", strings.NewReader(`{"model":"test"}`))
	request.Header.Set("X-AetherStack-Service-Token", strings.Repeat("r", 48))
	response, err := http.DefaultClient.Do(request)
	if err != nil {
		t.Fatal(err)
	}
	response.Body.Close()
	if response.StatusCode != http.StatusOK {
		t.Fatalf("authorized proxy returned %d", response.StatusCode)
	}
	if leaked := <-forwarded; leaked != "" {
		t.Fatalf("router service token leaked to worker: %q", leaked)
	}
}

func TestChatCompletionProxyQueueBoundAndClientCancellation(t *testing.T) {
	arrivals := make(chan struct{}, 4)
	release := make(chan struct{}, 4)
	upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, req *http.Request) {
		arrivals <- struct{}{}
		select {
		case <-release:
			w.WriteHeader(http.StatusOK)
			_, _ = io.WriteString(w, `{"ok":true}`)
		case <-req.Context().Done():
		}
	}))
	defer upstream.Close()

	router := NewRouter(Config{
		DecodeWorkers:    1,
		ChatUpstreams:    []string{upstream.URL},
		ChatMaxInFlight:  1,
		ChatMaxQueued:    1,
		ChatQueueTimeout: time.Second,
	})
	serve := func() (*httptest.ResponseRecorder, <-chan struct{}) {
		recorder := httptest.NewRecorder()
		done := make(chan struct{})
		request := httptest.NewRequest(http.MethodPost, "/v1/chat/completions", strings.NewReader(`{"model":"fake"}`))
		go func() { router.Handler().ServeHTTP(recorder, request); close(done) }()
		return recorder, done
	}

	first, firstDone := serve()
	select {
	case <-arrivals:
	case <-time.After(2 * time.Second):
		t.Fatal("first request did not reach upstream")
	}
	second, secondDone := serve()
	deadline := time.Now().Add(time.Second)
	for router.chatProxy.queueDepth.Load() != 1 && time.Now().Before(deadline) {
		time.Sleep(time.Millisecond)
	}
	if router.chatProxy.queueDepth.Load() != 1 {
		t.Fatal("second request did not enter bounded queue")
	}
	third := httptest.NewRecorder()
	router.Handler().ServeHTTP(third, httptest.NewRequest(http.MethodPost, "/v1/chat/completions", strings.NewReader(`{"model":"fake"}`)))
	if third.Code != http.StatusServiceUnavailable || !strings.Contains(third.Body.String(), "queue_full") {
		t.Fatalf("overload should be rejected with backpressure, got %d %s", third.Code, third.Body.String())
	}

	release <- struct{}{}
	select {
	case <-arrivals:
	case <-time.After(2 * time.Second):
		t.Fatal("queued request did not reach upstream after capacity opened")
	}
	release <- struct{}{}
	for _, done := range []<-chan struct{}{firstDone, secondDone} {
		select {
		case <-done:
		case <-time.After(2 * time.Second):
			t.Fatal("queued chat request did not complete")
		}
	}
	if first.Code != http.StatusOK || second.Code != http.StatusOK {
		t.Fatalf("accepted requests failed: first=%d second=%d", first.Code, second.Code)
	}
	if !strings.Contains(router.MetricsText(), "aetherstack_router_chat_rejected_total 1") {
		t.Fatal("backpressure rejection was not counted")
	}

	cancelStarted := make(chan struct{})
	upstreamCanceled := make(chan struct{})
	cancelUpstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, req *http.Request) {
		w.Header().Set("Content-Type", "text/event-stream")
		w.WriteHeader(http.StatusOK)
		_, _ = io.WriteString(w, "data: first\n\n")
		w.(http.Flusher).Flush()
		close(cancelStarted)
		select {
		case <-req.Context().Done():
			close(upstreamCanceled)
		case <-time.After(4 * time.Second):
		}
	}))
	defer cancelUpstream.Close()
	cancelRouter := NewRouter(Config{ChatUpstreams: []string{cancelUpstream.URL}})
	proxyServer := httptest.NewServer(cancelRouter.Handler())
	defer proxyServer.Close()
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	cancelRequest, err := http.NewRequestWithContext(ctx, http.MethodPost, proxyServer.URL+"/v1/chat/completions", strings.NewReader(`{"model":"fake"}`))
	if err != nil {
		t.Fatal(err)
	}
	clientDone := make(chan struct{})
	go func() {
		response, requestErr := http.DefaultClient.Do(cancelRequest)
		if requestErr == nil && response != nil {
			buffer := make([]byte, len("data:"))
			_, _ = response.Body.Read(buffer)
			_ = response.Body.Close()
		}
		close(clientDone)
	}()
	select {
	case <-cancelStarted:
	case <-time.After(2 * time.Second):
		cancel()
		t.Fatal("cancellation request did not reach upstream")
	}
	cancel()
	select {
	case <-clientDone:
	case <-time.After(2 * time.Second):
		t.Fatal("client request did not stop after cancellation")
	}
	select {
	case <-upstreamCanceled:
	case <-time.After(2 * time.Second):
		t.Fatal("upstream work continued after client cancellation")
	}
	drainDeadline := time.Now().Add(time.Second)
	for cancelRouter.InteractiveQueueDepth() != 0 && time.Now().Before(drainDeadline) {
		time.Sleep(time.Millisecond)
	}
	if cancelRouter.InteractiveQueueDepth() != 0 {
		t.Fatalf("canceled request left interactive queue depth %d", cancelRouter.InteractiveQueueDepth())
	}
}

func TestTeamChatRequiresTenantAssertionAndStripsCredentialsBeforeWorker(t *testing.T) {
	secret := strings.Repeat("s", 48)
	workerHeaders := make(chan http.Header, 1)
	upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, req *http.Request) {
		workerHeaders <- req.Header.Clone()
		w.Header().Set("Content-Type", "text/event-stream")
		_, _ = io.WriteString(w, "data: accepted\n\n")
	}))
	defer upstream.Close()

	workbenchToken := strings.Repeat("w", 48)
	tenantDigest := sha256.Sum256([]byte("tenant-a"))
	router := NewRouter(Config{
		TenantChatUpstreams:   map[string][]string{fmt.Sprintf("%x", tenantDigest): {upstream.URL}},
		ServiceToken:          strings.Repeat("r", 48),
		ChatServiceToken:      workbenchToken,
		TenantAssertionSecret: secret,
		TeamMode:              true,
	})
	server := httptest.NewServer(router.Handler())
	defer server.Close()

	request := func(token, assertion string) *http.Response {
		req, _ := http.NewRequest(http.MethodPost, server.URL+"/v1/chat/completions", strings.NewReader(`{"model":"fake","stream":true}`))
		req.Header.Set("Content-Type", "application/json")
		req.Header.Set("X-AetherStack-Service-Token", token)
		if assertion != "" {
			req.Header.Set("X-AetherStack-Tenant-Assertion", assertion)
		}
		req.Header.Set("X-Tenant-ID", "forged-worker-tenant")
		req.Header.Set("Authorization", "Bearer user-secret")
		response, err := http.DefaultClient.Do(req)
		if err != nil {
			t.Fatalf("chat request failed: %v", err)
		}
		return response
	}
	wrongCaller := request(strings.Repeat("r", 48), "")
	if wrongCaller.StatusCode != http.StatusUnauthorized {
		t.Fatalf("router-wide token should not authorize Workbench chat: %d", wrongCaller.StatusCode)
	}
	_ = wrongCaller.Body.Close()
	missing := request(workbenchToken, "")
	if missing.StatusCode != http.StatusUnauthorized {
		t.Fatalf("missing assertion should fail closed: %d", missing.StatusCode)
	}
	_ = missing.Body.Close()

	now := time.Now().Unix()
	valid := mintTestTenantAssertion(secret, "aetherstack-router", now, now+30, strings.Repeat("j", 24))
	accepted := request(workbenchToken, valid)
	body, err := io.ReadAll(accepted.Body)
	_ = accepted.Body.Close()
	if err != nil || accepted.StatusCode != http.StatusOK || string(body) != "data: accepted\n\n" {
		t.Fatalf("valid tenant chat should stream from worker: status=%d body=%q err=%v", accepted.StatusCode, body, err)
	}
	forwarded := <-workerHeaders
	for _, name := range []string{"Authorization", "X-AetherStack-Service-Token", "X-AetherStack-Tenant-Assertion", "X-Tenant-ID"} {
		if forwarded.Get(name) != "" {
			t.Errorf("worker received internal credential %s", name)
		}
	}
	replayed := request(workbenchToken, valid)
	if replayed.StatusCode != http.StatusUnauthorized {
		t.Fatalf("replayed assertion should fail closed: %d", replayed.StatusCode)
	}
	_ = replayed.Body.Close()
}

func TestTeamChatSelectsTenantPoolAndInjectsOnlyItsWorkerCredential(t *testing.T) {
	secret := strings.Repeat("s", 48)
	workbenchToken := strings.Repeat("w", 48)
	calls := make(chan string, 2)
	servers := map[string]*httptest.Server{}
	credentials := map[string]string{"tenant-a": strings.Repeat("a", 40), "tenant-b": strings.Repeat("b", 40)}
	namespaces := map[string]string{}
	for tenant, credential := range credentials {
		tenant, credential := tenant, credential
		server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, req *http.Request) {
			if req.Header.Get("Authorization") != "Bearer "+credential {
				t.Errorf("worker %s received wrong credential", tenant)
			}
			for _, header := range []string{"X-AetherStack-Service-Token", "X-AetherStack-Tenant-Assertion", "X-Tenant-ID"} {
				if req.Header.Get(header) != "" {
					t.Errorf("worker %s received internal header %s", tenant, header)
				}
			}
			calls <- tenant
			w.WriteHeader(http.StatusOK)
		}))
		servers[tenant] = server
		digest := sha256.Sum256([]byte(tenant))
		namespaces[tenant] = fmt.Sprintf("%x", digest)
		defer server.Close()
	}
	pools := map[string][]string{namespaces["tenant-a"]: {servers["tenant-a"].URL}, namespaces["tenant-b"]: {servers["tenant-b"].URL}}
	workerCredentials := map[string]string{namespaces["tenant-a"]: credentials["tenant-a"], namespaces["tenant-b"]: credentials["tenant-b"]}
	router := NewRouter(Config{TeamMode: true, ServiceToken: strings.Repeat("r", 48), ChatServiceToken: workbenchToken, TenantAssertionSecret: secret, TenantChatUpstreams: pools, TenantWorkerCredentials: workerCredentials})
	server := httptest.NewServer(router.Handler())
	defer server.Close()
	request := func(tenant string, n byte) *http.Response {
		token := mintTestTenantAssertionForTenant(secret, "aetherstack-router", time.Now().Unix(), time.Now().Unix()+30, strings.Repeat(string(n), 24), tenant)
		req, _ := http.NewRequest(http.MethodPost, server.URL+"/v1/chat/completions", strings.NewReader(`{"model":"fake"}`))
		req.Header.Set("X-AetherStack-Service-Token", workbenchToken)
		req.Header.Set("X-AetherStack-Tenant-Assertion", token)
		req.Header.Set("Authorization", "Bearer caller-secret")
		req.Header.Set("X-Tenant-ID", "forged")
		response, err := http.DefaultClient.Do(req)
		if err != nil {
			t.Fatal(err)
		}
		return response
	}
	for index, tenant := range []string{"tenant-a", "tenant-b"} {
		resp := request(tenant, byte('x'+index))
		resp.Body.Close()
		if resp.StatusCode != http.StatusOK {
			t.Fatalf("tenant %s got %d", tenant, resp.StatusCode)
		}
		if got := <-calls; got != tenant {
			t.Fatalf("tenant %s routed to %s", tenant, got)
		}
	}
	unknown := request("tenant-c", 'z')
	defer unknown.Body.Close()
	if unknown.StatusCode != http.StatusForbidden {
		t.Fatalf("unknown tenant should fail closed, got %d", unknown.StatusCode)
	}
	if len(calls) != 0 {
		t.Fatal("unknown tenant reached a worker")
	}
}

func TestWorkerHealthRemovesFailingDestinationAndRestoresIt(t *testing.T) {
	secret := strings.Repeat("s", 48)
	workbenchToken := strings.Repeat("w", 48)
	workerAHealthy := atomic.Bool{}
	workerAHealthy.Store(false)
	callsA, callsB := atomic.Int32{}, atomic.Int32{}
	makeWorker := func(healthy *atomic.Bool, calls *atomic.Int32) *httptest.Server {
		return httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, req *http.Request) {
			if req.URL.Path == "/health" {
				if healthy.Load() {
					w.WriteHeader(http.StatusOK)
				} else {
					w.WriteHeader(http.StatusServiceUnavailable)
				}
				return
			}
			calls.Add(1)
			w.WriteHeader(http.StatusOK)
		}))
	}
	workerA := makeWorker(&workerAHealthy, &callsA)
	defer workerA.Close()
	workerBHealthy := &atomic.Bool{}
	workerBHealthy.Store(true)
	workerB := makeWorker(workerBHealthy, &callsB)
	defer workerB.Close()
	digest := sha256.Sum256([]byte("tenant-a"))
	namespace := fmt.Sprintf("%x", digest)
	router := NewRouter(Config{TeamMode: true, ChatUpstreams: nil, ChatServiceToken: workbenchToken, TenantAssertionSecret: secret, TenantChatUpstreams: map[string][]string{namespace: {workerA.URL, workerB.URL}}})
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	if err := router.chatProxy.EnableHealthChecks(ctx, "/health", 25*time.Millisecond, 10*time.Millisecond); err != nil {
		t.Fatal(err)
	}
	deadline := time.Now().Add(time.Second)
	for router.chatProxy.healthyWorkers() != 1 && time.Now().Before(deadline) {
		time.Sleep(time.Millisecond)
	}
	if got := router.chatProxy.healthyWorkers(); got != 1 {
		t.Fatalf("expected one healthy worker, got %d", got)
	}
	server := httptest.NewServer(router.Handler())
	defer server.Close()
	post := func(jti string) int {
		now := time.Now().Unix()
		assertion := mintTestTenantAssertionForTenant(secret, "aetherstack-router", now, now+30, jti, "tenant-a")
		req, _ := http.NewRequest(http.MethodPost, server.URL+"/v1/chat/completions", strings.NewReader(`{"model":"fake"}`))
		req.Header.Set("X-AetherStack-Service-Token", workbenchToken)
		req.Header.Set("X-AetherStack-Tenant-Assertion", assertion)
		response, err := http.DefaultClient.Do(req)
		if err != nil {
			t.Fatal(err)
		}
		response.Body.Close()
		return response.StatusCode
	}
	if status := post(strings.Repeat("1", 24)); status != http.StatusOK {
		t.Fatalf("healthy backup worker request got %d", status)
	}
	if callsA.Load() != 0 || callsB.Load() != 1 {
		t.Fatalf("unhealthy worker received traffic: A=%d B=%d", callsA.Load(), callsB.Load())
	}
	workerAHealthy.Store(true)
	deadline = time.Now().Add(time.Second)
	for router.chatProxy.healthyWorkers() != 2 && time.Now().Before(deadline) {
		time.Sleep(time.Millisecond)
	}
	if got := router.chatProxy.healthyWorkers(); got != 2 {
		t.Fatalf("recovered worker was not restored, healthy=%d", got)
	}
	if status := post(strings.Repeat("2", 24)); status != http.StatusOK {
		t.Fatalf("request after recovery got %d", status)
	}
	if status := post(strings.Repeat("3", 24)); status != http.StatusOK {
		t.Fatalf("second request after recovery got %d", status)
	}
	if callsA.Load() != 1 || callsB.Load() != 2 {
		t.Fatalf("round robin did not include recovered worker: A=%d B=%d", callsA.Load(), callsB.Load())
	}
}
