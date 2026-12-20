package main

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"sync"
	"testing"
)

type readyzPayload struct {
	Status   string `json:"status"`
	Draining bool   `json:"draining"`
	Service  string `json:"service"`
}

func TestReadyzInitialReady(t *testing.T) {
	r := NewRouter(Config{})
	handler := r.Handler()

	if r.IsDraining() {
		t.Fatalf("expected IsDraining() to be false initially")
	}

	req := httptest.NewRequest(http.MethodGet, "/readyz", nil)
	rec := httptest.NewRecorder()
	handler.ServeHTTP(rec, req)

	if rec.Code != http.StatusOK {
		t.Fatalf("expected status 200, got %d (body=%s)", rec.Code, rec.Body.String())
	}

	var body readyzPayload
	if err := json.NewDecoder(rec.Body).Decode(&body); err != nil {
		t.Fatalf("failed to decode /readyz JSON: %v", err)
	}
	if body.Status != "ready" {
		t.Fatalf("expected status=ready, got %q", body.Status)
	}
	if body.Draining {
		t.Fatalf("expected draining=false, got true")
	}
	if body.Service != "aetherstack-router-go" {
		t.Fatalf("expected service=aetherstack-router-go, got %q", body.Service)
	}
}

func TestReadyzDrainingReturns503WhileHealthzStays200(t *testing.T) {
	r := NewRouter(Config{})
	handler := r.Handler()

	r.SetDraining(true)
	if !r.IsDraining() {
		t.Fatalf("expected IsDraining() to be true after SetDraining(true)")
	}

	readyReq := httptest.NewRequest(http.MethodGet, "/readyz", nil)
	readyRec := httptest.NewRecorder()
	handler.ServeHTTP(readyRec, readyReq)

	if readyRec.Code != http.StatusServiceUnavailable {
		t.Fatalf("expected /readyz status 503 when draining, got %d (body=%s)", readyRec.Code, readyRec.Body.String())
	}

	var body readyzPayload
	if err := json.NewDecoder(readyRec.Body).Decode(&body); err != nil {
		t.Fatalf("failed to decode /readyz JSON: %v", err)
	}
	if body.Status != "draining" {
		t.Fatalf("expected status=draining, got %q", body.Status)
	}
	if !body.Draining {
		t.Fatalf("expected draining=true, got false")
	}
	if body.Service != "aetherstack-router-go" {
		t.Fatalf("expected service=aetherstack-router-go, got %q", body.Service)
	}

	healthReq := httptest.NewRequest(http.MethodGet, "/healthz", nil)
	healthRec := httptest.NewRecorder()
	handler.ServeHTTP(healthRec, healthReq)

	if healthRec.Code != http.StatusOK {
		t.Fatalf("expected /healthz status 200 while draining, got %d (body=%s)", healthRec.Code, healthRec.Body.String())
	}
}

func TestReadyzRestoreAfterDraining(t *testing.T) {
	r := NewRouter(Config{})
	handler := r.Handler()

	r.SetDraining(true)
	reqDraining := httptest.NewRequest(http.MethodGet, "/readyz", nil)
	recDraining := httptest.NewRecorder()
	handler.ServeHTTP(recDraining, reqDraining)
	if recDraining.Code != http.StatusServiceUnavailable {
		t.Fatalf("expected 503 while draining, got %d", recDraining.Code)
	}

	r.SetDraining(false)
	if r.IsDraining() {
		t.Fatalf("expected IsDraining() to be false after SetDraining(false)")
	}

	reqReady := httptest.NewRequest(http.MethodGet, "/readyz", nil)
	recReady := httptest.NewRecorder()
	handler.ServeHTTP(recReady, reqReady)
	if recReady.Code != http.StatusOK {
		t.Fatalf("expected 200 after SetDraining(false), got %d (body=%s)", recReady.Code, recReady.Body.String())
	}

	var body readyzPayload
	if err := json.NewDecoder(recReady.Body).Decode(&body); err != nil {
		t.Fatalf("failed to decode /readyz JSON: %v", err)
	}
	if body.Status != "ready" || body.Draining || body.Service != "aetherstack-router-go" {
		t.Fatalf("unexpected /readyz payload after restore: %+v", body)
	}
}

func TestReadyzConcurrentSetDrainingAndReads(t *testing.T) {
	r := NewRouter(Config{})
	handler := r.Handler()

	const writers = 4
	const readers = 8
	const iterations = 200

	var wg sync.WaitGroup
	wg.Add(writers + readers)

	for w := 0; w < writers; w++ {
		go func(id int) {
			defer wg.Done()
			for i := 0; i < iterations; i++ {
				r.SetDraining((i+id)%2 == 0)
			}
		}(w)
	}

	for rd := 0; rd < readers; rd++ {
		go func() {
			defer wg.Done()
			for i := 0; i < iterations; i++ {
				req := httptest.NewRequest(http.MethodGet, "/readyz", nil)
				rec := httptest.NewRecorder()
				handler.ServeHTTP(rec, req)

				var body readyzPayload
				if err := json.NewDecoder(rec.Body).Decode(&body); err != nil {
					t.Errorf("failed to decode /readyz response: %v", err)
					return
				}
				switch rec.Code {
				case http.StatusOK:
					if body.Status != "ready" || body.Draining || body.Service != "aetherstack-router-go" {
						t.Errorf("inconsistent 200 payload: %+v", body)
						return
					}
				case http.StatusServiceUnavailable:
					if body.Status != "draining" || !body.Draining || body.Service != "aetherstack-router-go" {
						t.Errorf("inconsistent 503 payload: %+v", body)
						return
					}
				default:
					t.Errorf("unexpected status code: %d", rec.Code)
					return
				}
			}
		}()
	}

	wg.Wait()
}
