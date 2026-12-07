package main

import (
	"bytes"
	"encoding/json"
	"io"
	"math"
	"net/http"
	"strings"
	"time"
)

const (
	maxAccountingJSONBytes = 4 << 20
	maxAccountingSSELine   = 1 << 20
)

type tokenUsage struct {
	PromptTokens     int `json:"prompt_tokens"`
	CompletionTokens int `json:"completion_tokens"`
	TotalTokens      int `json:"total_tokens"`
}

type sseChunkPayload struct {
	Choices []struct {
		Delta struct {
			Content string `json:"content"`
		} `json:"delta"`
	} `json:"choices"`
	Usage *tokenUsage `json:"usage"`
}

type jsonCompletionPayload struct {
	Usage *tokenUsage `json:"usage"`
}

// responseAccounting captures per-request TTFT, TPOT, latency, status, and token counts.
type responseAccounting struct {
	StatusCode       int
	FirstByteSeen    bool
	TTFTDuration     time.Duration
	TTFTMs           float64
	TotalMs          float64
	TPOTMs           float64
	PromptTokens     int
	CompletionTokens int
}

type tokenStreamParser struct {
	isSSE                 bool
	isJSON                bool
	modeResolved          bool
	sseLineBuf            bytes.Buffer
	sseOverflow           bool
	jsonBuf               bytes.Buffer
	jsonOverflow          bool
	deltaChunks           int
	usagePromptTokens     int
	usageCompletionTokens int
	hasUsageCompletion    bool
}

func (p *tokenStreamParser) resolveMode(contentType string) {
	if p.modeResolved {
		return
	}
	ct := strings.ToLower(contentType)
	switch {
	case strings.Contains(ct, "text/event-stream"):
		p.isSSE = true
		p.modeResolved = true
	case strings.Contains(ct, "application/json"):
		p.isJSON = true
		p.modeResolved = true
	}
}

func (p *tokenStreamParser) feed(contentType string, chunk []byte) {
	if len(chunk) == 0 {
		return
	}
	if !p.modeResolved {
		p.resolveMode(contentType)
	}
	if p.isSSE {
		p.feedSSE(chunk)
		return
	}
	if p.isJSON {
		if !p.jsonOverflow {
			if p.jsonBuf.Len()+len(chunk) > maxAccountingJSONBytes {
				p.jsonOverflow = true
				p.jsonBuf.Reset()
				return
			}
			_, _ = p.jsonBuf.Write(chunk)
		}
	}
}

func (p *tokenStreamParser) feedSSE(chunk []byte) {
	for len(chunk) > 0 {
		nl := bytes.IndexByte(chunk, '\n')
		if nl < 0 {
			if !p.sseOverflow {
				if p.sseLineBuf.Len()+len(chunk) > maxAccountingSSELine {
					p.sseOverflow = true
					p.sseLineBuf.Reset()
				} else {
					_, _ = p.sseLineBuf.Write(chunk)
				}
			}
			return
		}
		segment := chunk[:nl]
		chunk = chunk[nl+1:]
		if p.sseOverflow {
			p.sseOverflow = false
			p.sseLineBuf.Reset()
			continue
		}
		if p.sseLineBuf.Len() > 0 {
			if p.sseLineBuf.Len()+len(segment) <= maxAccountingSSELine {
				_, _ = p.sseLineBuf.Write(segment)
				p.processSSELine(p.sseLineBuf.Bytes())
			}
			p.sseLineBuf.Reset()
		} else {
			p.processSSELine(segment)
		}
	}
}

func (p *tokenStreamParser) processSSELine(rawLine []byte) {
	line := strings.TrimRight(string(rawLine), "\r")
	if !strings.HasPrefix(line, "data:") {
		return
	}
	payload := strings.TrimSpace(strings.TrimPrefix(line, "data:"))
	if payload == "" || payload == "[DONE]" {
		return
	}
	var chunk sseChunkPayload
	if err := json.Unmarshal([]byte(payload), &chunk); err != nil {
		return
	}
	if chunk.Usage != nil {
		if chunk.Usage.PromptTokens > 0 {
			p.usagePromptTokens = chunk.Usage.PromptTokens
		}
		if chunk.Usage.CompletionTokens > 0 {
			p.usageCompletionTokens = chunk.Usage.CompletionTokens
			p.hasUsageCompletion = true
		}
	}
	if len(chunk.Choices) > 0 && chunk.Choices[0].Delta.Content != "" {
		p.deltaChunks++
	}
}

func (p *tokenStreamParser) finalize() (promptTokens, completionTokens int) {
	if p.isSSE {
		if !p.sseOverflow && p.sseLineBuf.Len() > 0 {
			p.processSSELine(p.sseLineBuf.Bytes())
			p.sseLineBuf.Reset()
		}
		completion := p.deltaChunks
		if p.hasUsageCompletion {
			completion = p.usageCompletionTokens
		}
		return p.usagePromptTokens, completion
	}
	if p.isJSON && !p.jsonOverflow && p.jsonBuf.Len() > 0 {
		var payload jsonCompletionPayload
		if err := json.Unmarshal(p.jsonBuf.Bytes(), &payload); err == nil && payload.Usage != nil {
			return payload.Usage.PromptTokens, payload.Usage.CompletionTokens
		}
	}
	return 0, 0
}

func computeTPOTMs(totalMs, ttftMs float64, completionTokens int, firstByteSeen bool) float64 {
	if !firstByteSeen || completionTokens <= 1 {
		return 0
	}
	decodeMs := totalMs - ttftMs
	if decodeMs < 0 {
		decodeMs = 0
	}
	denom := completionTokens - 1
	if denom < 1 {
		denom = 1
	}
	return decodeMs / float64(denom)
}

func roundMs(v float64) float64 {
	return math.Round(v*1000.0) / 1000.0
}

// accountingResponseWriter wraps http.ResponseWriter with zero buffering while preserving http.Flusher
// so SSE chunks flush immediately to the client.
type accountingResponseWriter struct {
	w             http.ResponseWriter
	dispatchStart time.Time
	statusCode    int
	wroteHeader   bool
	firstByteSeen bool
	ttftDuration  time.Duration
	parser        tokenStreamParser
}

func newAccountingResponseWriter(w http.ResponseWriter, dispatchStart time.Time) *accountingResponseWriter {
	return &accountingResponseWriter{
		w:             w,
		dispatchStart: dispatchStart,
	}
}

func (a *accountingResponseWriter) Header() http.Header {
	return a.w.Header()
}

func (a *accountingResponseWriter) WriteHeader(statusCode int) {
	if !a.wroteHeader {
		a.statusCode = statusCode
		a.wroteHeader = true
		a.parser.resolveMode(a.w.Header().Get("Content-Type"))
	}
	a.w.WriteHeader(statusCode)
}

func (a *accountingResponseWriter) Write(p []byte) (int, error) {
	if !a.wroteHeader {
		a.statusCode = http.StatusOK
		a.wroteHeader = true
		a.parser.resolveMode(a.w.Header().Get("Content-Type"))
	}
	if len(p) > 0 && !a.firstByteSeen {
		a.firstByteSeen = true
		a.ttftDuration = time.Since(a.dispatchStart)
		if a.ttftDuration < 0 {
			a.ttftDuration = 0
		}
	}
	n, err := a.w.Write(p)
	if n > 0 {
		a.parser.feed(a.w.Header().Get("Content-Type"), p[:n])
	}
	return n, err
}

func (a *accountingResponseWriter) Flush() {
	if f, ok := a.w.(http.Flusher); ok {
		f.Flush()
	}
}

func (a *accountingResponseWriter) Unwrap() http.ResponseWriter {
	return a.w
}

func (a *accountingResponseWriter) Finalize() responseAccounting {
	totalDur := time.Since(a.dispatchStart)
	if totalDur < 0 {
		totalDur = 0
	}
	totalMs := float64(totalDur.Nanoseconds()) / 1e6
	ttftMs := float64(a.ttftDuration.Nanoseconds()) / 1e6
	promptTokens, completionTokens := a.parser.finalize()
	tpotMs := computeTPOTMs(totalMs, ttftMs, completionTokens, a.firstByteSeen)
	return responseAccounting{
		StatusCode:       a.statusCode,
		FirstByteSeen:    a.firstByteSeen,
		TTFTDuration:     a.ttftDuration,
		TTFTMs:           roundMs(ttftMs),
		TotalMs:          roundMs(totalMs),
		TPOTMs:           roundMs(tpotMs),
		PromptTokens:     promptTokens,
		CompletionTokens: completionTokens,
	}
}

// accountHTTPResponseBody consumes an HTTP response stream (SSE or JSON) to compute TTFT/TPOT/tokens.
func accountHTTPResponseBody(statusCode int, contentType string, body io.Reader, dispatchStart time.Time) (responseAccounting, error) {
	var parser tokenStreamParser
	parser.resolveMode(contentType)
	var firstByteSeen bool
	var ttftDuration time.Duration

	buf := make([]byte, 8192)
	var readErr error
	for {
		n, err := body.Read(buf)
		if n > 0 {
			if !firstByteSeen {
				firstByteSeen = true
				ttftDuration = time.Since(dispatchStart)
				if ttftDuration < 0 {
					ttftDuration = 0
				}
			}
			parser.feed(contentType, buf[:n])
		}
		if err != nil {
			if err != io.EOF {
				readErr = err
			}
			break
		}
	}

	totalDur := time.Since(dispatchStart)
	if totalDur < 0 {
		totalDur = 0
	}
	totalMs := float64(totalDur.Nanoseconds()) / 1e6
	ttftMs := float64(ttftDuration.Nanoseconds()) / 1e6
	promptTokens, completionTokens := parser.finalize()
	tpotMs := computeTPOTMs(totalMs, ttftMs, completionTokens, firstByteSeen)

	return responseAccounting{
		StatusCode:       statusCode,
		FirstByteSeen:    firstByteSeen,
		TTFTDuration:     ttftDuration,
		TTFTMs:           roundMs(ttftMs),
		TotalMs:          roundMs(totalMs),
		TPOTMs:           roundMs(tpotMs),
		PromptTokens:     promptTokens,
		CompletionTokens: completionTokens,
	}, readErr
}
