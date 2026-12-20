package main

import (
	"context"
	"flag"
	"log"
	"net/http"
	"os"
	"os/signal"
	"runtime"
	"strconv"
	"strings"
	"syscall"
	"time"
	"unicode"
)

func main() {
	addr := flag.String("addr", ":8090", "HTTP listen address")
	prefillWorkers := flag.Int("prefill-workers", 4, "Number of prefill pool workers")
	decodeWorkers := flag.Int("decode-workers", 4, "Number of decode pool workers")
	rdmaGbps := flag.Float64("rdma-gbps", 400.0, "Default RDMA interconnect bandwidth in Gbps")
	chatUpstreams := flag.String("chat-upstreams", os.Getenv("AETHERSTACK_CHAT_UPSTREAMS"), "Comma-separated OpenAI-compatible worker base URLs")
	decodeURLsFlag := flag.String("decode-urls", os.Getenv("AETHERSTACK_DECODE_URLS"), "Comma-separated OpenAI-compatible decode worker base URLs")
	prefillURLsFlag := flag.String("prefill-urls", os.Getenv("AETHERSTACK_PREFILL_URLS"), "Comma-separated OpenAI-compatible prefill worker base URLs")
	guardrailsURL := flag.String("guardrails-url", os.Getenv("AETHERSTACK_GUARDRAILS_URL"), "Optional Plane 5 guardrails sidecar base URL for inline POST /v1/check")
	guardrailsTimeout := flag.Duration("guardrails-timeout", defaultGuardrailsTimeout, "Timeout for inline guardrails /v1/check calls")
	shadowURL := flag.String("shadow-url", os.Getenv("AETHERSTACK_SHADOW_URL"), "Optional shadow-mirror OpenAI-compatible worker base URL")
	shadowSampleRate := flag.Float64("shadow-sample-rate", envFloatOr("AETHERSTACK_SHADOW_SAMPLE_RATE", 0.0), "Shadow-mirror sampling probability in [0.0, 1.0]")
	shadowMaxInFlight := flag.Int("shadow-max-inflight", envIntOr("AETHERSTACK_SHADOW_MAX_INFLIGHT", defaultShadowMaxInFlight), "Maximum concurrent background shadow-mirror requests")
	tenantPoolsJSON := os.Getenv("AETHERSTACK_CHAT_TENANT_UPSTREAMS")
	tenantCredentialsJSON := os.Getenv("AETHERSTACK_CHAT_TENANT_CREDENTIALS")
	chatMaxInFlight := flag.Int("chat-max-in-flight", 8, "Maximum concurrent chat completion upstream requests")
	chatMaxQueued := flag.Int("chat-max-queued", 32, "Maximum chat completion requests waiting for an upstream")
	chatQueueTimeout := flag.Duration("chat-queue-timeout", 5*time.Second, "Maximum time a chat request waits for an upstream slot")
	chatHealthPath := flag.String("chat-health-path", envOr("AETHERSTACK_CHAT_HEALTH_PATH", "/health"), "Worker health endpoint path")
	chatHealthInterval := flag.Duration("chat-health-interval", 5*time.Second, "Interval between worker health probes")
	chatHealthTimeout := flag.Duration("chat-health-timeout", time.Second, "Timeout for each worker health probe")
	flag.Parse()

	upstreamURLs, err := parseChatUpstreams(strings.TrimSpace(*chatUpstreams))
	if err != nil {
		log.Fatalf("invalid --chat-upstreams: %v", err)
	}
	decodeURLs, err := parseChatUpstreams(strings.TrimSpace(*decodeURLsFlag))
	if err != nil {
		log.Fatalf("invalid --decode-urls: %v", err)
	}
	prefillURLs, err := parseChatUpstreams(strings.TrimSpace(*prefillURLsFlag))
	if err != nil {
		log.Fatalf("invalid --prefill-urls: %v", err)
	}
	tenantPools, tenantCredentials, err := parseTenantChatConfig(tenantPoolsJSON, tenantCredentialsJSON)
	if err != nil {
		log.Fatalf("invalid tenant chat configuration: %v", err)
	}
	effectiveDecodeURLs := upstreamURLs
	if len(decodeURLs) > 0 {
		effectiveDecodeURLs = decodeURLs
	}
	validatorProxy, err := NewChatCompletionProxy(effectiveDecodeURLs, *chatMaxInFlight, *chatMaxQueued, *chatQueueTimeout)
	if err != nil {
		log.Fatalf("invalid chat proxy configuration: %v", err)
	}
	if err := validatorProxy.ConfigurePrefillUpstreams(prefillURLs); err != nil {
		log.Fatalf("invalid prefill worker configuration: %v", err)
	}
	guardrailsToken := os.Getenv("AETHERSTACK_GUARDRAILS_TOKEN")
	if err := validatorProxy.ConfigureGuardrails(*guardrailsURL, guardrailsToken, *guardrailsTimeout); err != nil {
		log.Fatalf("invalid --guardrails-url: %v", err)
	}
	if err := validatorProxy.ConfigureShadow(*shadowURL, *shadowSampleRate, *shadowMaxInFlight, defaultShadowTimeout); err != nil {
		log.Fatalf("invalid shadow configuration: %v", err)
	}
	serviceToken := os.Getenv("AETHERSTACK_ROUTER_TOKEN")
	chatServiceToken := os.Getenv("AETHERSTACK_ROUTER_FROM_WORKBENCH_TOKEN")
	assertionSecret := os.Getenv("AETHERSTACK_TENANT_ASSERTION_SECRET")
	teamMode := strings.EqualFold(strings.TrimSpace(os.Getenv("AETHERSTACK_AUTH_MODE")), "oidc_api")
	if teamMode && serviceToken == "" {
		log.Fatal("AETHERSTACK_ROUTER_TOKEN is required when AETHERSTACK_AUTH_MODE=oidc_api")
	}
	if teamMode && (len(effectiveDecodeURLs) != 0 || len(prefillURLs) != 0) {
		log.Fatal("shared worker URLs (--chat-upstreams/--decode-urls/--prefill-urls) are forbidden in oidc_api mode; configure per-tenant pools")
	}
	if teamMode && (len(chatServiceToken) < 32 || strings.IndexFunc(chatServiceToken, unicode.IsSpace) >= 0) {
		log.Fatal("AETHERSTACK_ROUTER_FROM_WORKBENCH_TOKEN must contain at least 32 non-whitespace characters in oidc_api mode")
	}
	if teamMode && (len(assertionSecret) < 32 || strings.IndexFunc(assertionSecret, unicode.IsSpace) >= 0) {
		log.Fatal("AETHERSTACK_TENANT_ASSERTION_SECRET must contain at least 32 non-whitespace characters in oidc_api mode")
	}
	if teamMode {
		validator, validationErr := NewChatCompletionProxy(nil, *chatMaxInFlight, *chatMaxQueued, *chatQueueTimeout)
		if validationErr == nil {
			validationErr = validator.ConfigureTenantPools(tenantPools, tenantCredentials)
		}
		if validationErr != nil {
			log.Fatalf("invalid tenant worker configuration: %v", validationErr)
		}
	}
	if teamMode && chatServiceToken == serviceToken {
		log.Fatal("AETHERSTACK_ROUTER_FROM_WORKBENCH_TOKEN must be distinct from AETHERSTACK_ROUTER_TOKEN")
	}
	if serviceToken != "" && (len(serviceToken) < 32 || strings.IndexFunc(serviceToken, unicode.IsSpace) >= 0) {
		log.Fatal("AETHERSTACK_ROUTER_TOKEN must contain at least 32 non-whitespace characters")
	}

	drainTimeoutSec := envFloatOr("AETHERSTACK_DRAIN_TIMEOUT_S", 10.0)
	if drainTimeoutSec <= 0 {
		drainTimeoutSec = 10.0
	}
	drainTimeout := time.Duration(drainTimeoutSec * float64(time.Second))

	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	router := NewRouter(Config{
		PrefillWorkers:          *prefillWorkers,
		DecodeWorkers:           *decodeWorkers,
		RDMAGbps:                *rdmaGbps,
		ChatUpstreams:           upstreamURLs,
		DecodeURLs:              decodeURLs,
		PrefillURLs:             prefillURLs,
		GuardrailsURL:           strings.TrimSpace(*guardrailsURL),
		GuardrailsToken:         guardrailsToken,
		GuardrailsTimeout:       *guardrailsTimeout,
		ShadowURL:               strings.TrimSpace(*shadowURL),
		ShadowSampleRate:        *shadowSampleRate,
		ShadowMaxInFlight:       *shadowMaxInFlight,
		TenantChatUpstreams:     tenantPools,
		TenantWorkerCredentials: tenantCredentials,
		ChatMaxInFlight:         *chatMaxInFlight,
		ChatMaxQueued:           *chatMaxQueued,
		ChatQueueTimeout:        *chatQueueTimeout,
		ServiceToken:            serviceToken,
		ChatServiceToken:        chatServiceToken,
		TenantAssertionSecret:   assertionSecret,
		TeamMode:                teamMode,
	})
	if err := router.chatProxy.EnableHealthChecks(ctx, *chatHealthPath, *chatHealthInterval, *chatHealthTimeout); err != nil {
		log.Fatalf("invalid worker health configuration: %v", err)
	}

	srv := &http.Server{
		Addr:              *addr,
		Handler:           router.Handler(),
		ReadHeaderTimeout: 5 * time.Second,
		ReadTimeout:       10 * time.Second,
		// Streaming model responses use request-scoped cancellation and an upstream
		// response-header timeout; a short WriteTimeout would truncate streams.
		WriteTimeout: 0,
		IdleTimeout:  60 * time.Second,
	}

	go func() {
		log.Printf(
			"aetherstack-router-go listening on %s (go=%s, gomaxprocs=%d, prefill=%d, decode=%d, rdma=%.0fGbps)",
			*addr, runtime.Version(), runtime.GOMAXPROCS(0), *prefillWorkers, *decodeWorkers, *rdmaGbps,
		)
		if err := srv.ListenAndServe(); err != nil && err != http.ErrServerClosed {
			log.Fatalf("server error: %v", err)
		}
	}()

	<-ctx.Done()
	router.SetDraining(true)
	log.Printf("graceful drain started: /readyz now returning 503; shutting down HTTP server (timeout=%s)...", drainTimeout)
	shutdownCtx, cancel := context.WithTimeout(context.Background(), drainTimeout)
	defer cancel()
	if err := srv.Shutdown(shutdownCtx); err != nil {
		log.Fatalf("graceful shutdown failed: %v", err)
	}
	log.Printf("shutdown complete")
}

func envOr(name, fallback string) string {
	if value := strings.TrimSpace(os.Getenv(name)); value != "" {
		return value
	}
	return fallback
}

func envFloatOr(name string, fallback float64) float64 {
	raw := strings.TrimSpace(os.Getenv(name))
	if raw == "" {
		return fallback
	}
	v, err := strconv.ParseFloat(raw, 64)
	if err != nil {
		log.Fatalf("invalid %s=%q: %v", name, raw, err)
	}
	return v
}

func envIntOr(name string, fallback int) int {
	raw := strings.TrimSpace(os.Getenv(name))
	if raw == "" {
		return fallback
	}
	v, err := strconv.Atoi(raw)
	if err != nil {
		log.Fatalf("invalid %s=%q: %v", name, raw, err)
	}
	return v
}
