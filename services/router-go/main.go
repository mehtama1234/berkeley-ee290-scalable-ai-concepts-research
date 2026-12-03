package main

import (
	"context"
	"flag"
	"log"
	"net/http"
	"os/signal"
	"runtime"
	"syscall"
	"time"
)

func main() {
	addr := flag.String("addr", ":8090", "HTTP listen address")
	prefillWorkers := flag.Int("prefill-workers", 4, "Number of prefill pool workers")
	decodeWorkers := flag.Int("decode-workers", 4, "Number of decode pool workers")
	rdmaGbps := flag.Float64("rdma-gbps", 400.0, "Default RDMA interconnect bandwidth in Gbps")
	flag.Parse()

	router := NewRouter(Config{
		PrefillWorkers: *prefillWorkers,
		DecodeWorkers:  *decodeWorkers,
		RDMAGbps:       *rdmaGbps,
	})

	srv := &http.Server{
		Addr:              *addr,
		Handler:           router.Handler(),
		ReadHeaderTimeout: 5 * time.Second,
		ReadTimeout:       10 * time.Second,
		WriteTimeout:      10 * time.Second,
		IdleTimeout:       60 * time.Second,
	}

	ctx, stop := signal.NotifyContext(context.Background(), syscall.SIGINT, syscall.SIGTERM)
	defer stop()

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
