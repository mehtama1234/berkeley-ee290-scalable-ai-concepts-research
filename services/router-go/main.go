package main

import (
	"context"
	"flag"
	"log"
	"net/http"
	"os"
	"os/signal"
	"runtime"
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
	tenantPools, tenantCredentials, err := parseTenantChatConfig(tenantPoolsJSON, tenantCredentialsJSON)
	if err != nil {
		log.Fatalf("invalid tenant chat configuration: %v", err)
	}
	if _, err := NewChatCompletionProxy(upstreamURLs, *chatMaxInFlight, *chatMaxQueued, *chatQueueTimeout); err != nil {
		log.Fatalf("invalid chat proxy configuration: %v", err)
	}
	serviceToken := os.Getenv("AETHERSTACK_ROUTER_TOKEN")
	chatServiceToken := os.Getenv("AETHERSTACK_ROUTER_FROM_WORKBENCH_TOKEN")
	assertionSecret := os.Getenv("AETHERSTACK_TENANT_ASSERTION_SECRET")
	teamMode := strings.EqualFold(strings.TrimSpace(os.Getenv("AETHERSTACK_AUTH_MODE")), "oidc_api")
	if teamMode && serviceToken == "" {
		log.Fatal("AETHERSTACK_ROUTER_TOKEN is required when AETHERSTACK_AUTH_MODE=oidc_api")
	}
	if teamMode && len(upstreamURLs) != 0 {
		log.Fatal("AETHERSTACK_CHAT_UPSTREAMS is forbidden in oidc_api mode; configure per-tenant pools")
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

	ctx, stop := signal.NotifyContext(context.Background(), syscall.SIGINT, syscall.SIGTERM)
	defer stop()
	router := NewRouter(Config{
		PrefillWorkers:          *prefillWorkers,
		DecodeWorkers:           *decodeWorkers,
		RDMAGbps:                *rdmaGbps,
		ChatUpstreams:           upstreamURLs,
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
	log.Printf("shutting down gracefully...")
	shutdownCtx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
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
