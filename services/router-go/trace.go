package main

import (
	"context"
	"crypto/rand"
	"encoding/hex"
	"fmt"
	"net/http"
	"strings"
	"sync/atomic"
	"time"
)

const (
	traceparentHeader = "traceparent"
	traceIDHeader     = "X-AetherStack-Trace-Id"
)

type traceContextKey struct{}

// TraceContext holds the W3C traceparent state for a request and its downstream calls.
type TraceContext struct {
	TraceID      string
	SpanID       string
	ParentSpanID string
	Traceparent  string
}

var fallbackEntropySeq atomic.Uint64

func randomNonZeroHex(numBytes int) string {
	buf := make([]byte, numBytes)
	for attempt := 0; attempt < 4; attempt++ {
		if _, err := rand.Read(buf); err != nil {
			// Deterministic fallback only if OS CSPRNG fails.
			seq := fallbackEntropySeq.Add(1)
			now := uint64(time.Now().UnixNano())
			for i := 0; i < numBytes; i++ {
				buf[i] = byte((now >> uint((i%8)*8)) ^ (seq >> uint((i%8)*8)) ^ uint64(i*31+17))
			}
		}
		allZero := true
		for _, b := range buf {
			if b != 0 {
				allZero = false
				break
			}
		}
		if !allZero {
			return hex.EncodeToString(buf)
		}
	}
	buf[numBytes-1] = 1
	return hex.EncodeToString(buf)
}

func isLowerHexNonZero(s string, expectedLen int) bool {
	if len(s) != expectedLen {
		return false
	}
	allZero := true
	for i := 0; i < len(s); i++ {
		c := s[i]
		isDigit := c >= '0' && c <= '9'
		isHexLower := c >= 'a' && c <= 'f'
		if !isDigit && !isHexLower {
			return false
		}
		if c != '0' {
			allZero = false
		}
	}
	return !allZero
}

func isLowerHex(s string, expectedLen int) bool {
	if len(s) != expectedLen {
		return false
	}
	for i := 0; i < len(s); i++ {
		c := s[i]
		if !((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f')) {
			return false
		}
	}
	return true
}

// parseTraceparent validates a W3C traceparent header (`version-trace_id-parent_id-trace_flags`).
func parseTraceparent(raw string) (traceID, parentSpanID string, ok bool) {
	raw = strings.TrimSpace(raw)
	if raw == "" {
		return "", "", false
	}
	parts := strings.Split(raw, "-")
	if len(parts) != 4 {
		return "", "", false
	}
	version, tid, pid, flags := parts[0], parts[1], parts[2], parts[3]
	if !isLowerHex(version, 2) || version == "ff" {
		return "", "", false
	}
	if !isLowerHexNonZero(tid, 32) {
		return "", "", false
	}
	if !isLowerHexNonZero(pid, 16) {
		return "", "", false
	}
	if !isLowerHex(flags, 2) {
		return "", "", false
	}
	return tid, pid, true
}

// resolveTraceContext preserves a valid incoming W3C trace-id while creating a fresh child span-id,
// or generates a fresh trace-id and span-id when the header is missing or invalid.
func resolveTraceContext(req *http.Request) TraceContext {
	var incoming string
	if req != nil {
		incoming = req.Header.Get(traceparentHeader)
	}
	traceID, parentSpanID, ok := parseTraceparent(incoming)
	if !ok {
		traceID = randomNonZeroHex(16)
		parentSpanID = ""
	}
	spanID := randomNonZeroHex(8)
	return TraceContext{
		TraceID:      traceID,
		SpanID:       spanID,
		ParentSpanID: parentSpanID,
		Traceparent:  fmt.Sprintf("00-%s-%s-01", traceID, spanID),
	}
}

func withTraceContext(ctx context.Context, tc TraceContext) context.Context {
	return context.WithValue(ctx, traceContextKey{}, tc)
}

func traceContextFromContext(ctx context.Context) (TraceContext, bool) {
	if ctx == nil {
		return TraceContext{}, false
	}
	tc, ok := ctx.Value(traceContextKey{}).(TraceContext)
	return tc, ok && tc.TraceID != "" && tc.Traceparent != ""
}
