package main

import (
	"crypto/hmac"
	"crypto/sha256"
	"encoding/base64"
	"encoding/json"
	"errors"
	"fmt"
	"strings"
	"sync"
	"time"
	"unicode"
)

const maxTenantAssertionTTL = 60 * time.Second

type tenantNamespaceContextKey struct{}

type tenantAssertionClaims struct {
	Issuer   string `json:"iss"`
	Audience string `json:"aud"`
	Subject  string `json:"sub"`
	TenantID string `json:"tenant_id"`
	IssuedAt int64  `json:"iat"`
	Expires  int64  `json:"exp"`
	TokenID  string `json:"jti"`
}

type TenantAssertionVerifier struct {
	secret   []byte
	audience string
	mu       sync.Mutex
	seen     map[string]int64
}

func newTenantAssertionVerifier(secret, audience string) *TenantAssertionVerifier {
	if len(secret) < 32 || strings.IndexFunc(secret, unicode.IsSpace) >= 0 || audience == "" {
		return nil
	}
	return &TenantAssertionVerifier{secret: []byte(secret), audience: audience, seen: make(map[string]int64)}
}

func (v *TenantAssertionVerifier) Verify(token string) error {
	_, err := v.VerifyClaims(token)
	return err
}

func (v *TenantAssertionVerifier) VerifyClaims(token string) (string, error) {
	if v == nil || token == "" || len(token) > 8192 {
		return "", errors.New("invalid tenant assertion")
	}
	parts := strings.Split(token, ".")
	if len(parts) != 3 {
		return "", errors.New("invalid tenant assertion")
	}
	headerBytes, err := base64.RawURLEncoding.DecodeString(parts[0])
	if err != nil {
		return "", errors.New("invalid tenant assertion header")
	}
	var header map[string]any
	if err := json.Unmarshal(headerBytes, &header); err != nil || len(header) != 2 || header["alg"] != "HS256" || header["typ"] != "JWT" {
		return "", errors.New("invalid tenant assertion header")
	}
	claimsBytes, err := base64.RawURLEncoding.DecodeString(parts[1])
	if err != nil {
		return "", errors.New("invalid tenant assertion claims")
	}
	signature, err := base64.RawURLEncoding.DecodeString(parts[2])
	if err != nil {
		return "", errors.New("invalid tenant assertion signature")
	}
	mac := hmac.New(sha256.New, v.secret)
	_, _ = mac.Write([]byte(parts[0] + "." + parts[1]))
	if !hmac.Equal(signature, mac.Sum(nil)) {
		return "", errors.New("invalid tenant assertion signature")
	}
	var claims tenantAssertionClaims
	if err := json.Unmarshal(claimsBytes, &claims); err != nil {
		return "", errors.New("invalid tenant assertion claims")
	}
	if claims.Issuer != "aetherstack-workbench" || claims.Audience != v.audience ||
		!validAssertionText(claims.Subject, 255) || !validAssertionText(claims.TenantID, 200) ||
		len(claims.TokenID) < 16 || len(claims.TokenID) > 100 || claims.Expires <= claims.IssuedAt ||
		claims.Expires-claims.IssuedAt > int64(maxTenantAssertionTTL/time.Second) {
		return "", errors.New("invalid tenant assertion claims")
	}
	now := time.Now().Unix()
	if claims.IssuedAt > now+5 || claims.Expires <= now {
		return "", errors.New("tenant assertion is expired or not yet valid")
	}
	v.mu.Lock()
	defer v.mu.Unlock()
	for tokenID, expiry := range v.seen {
		if expiry <= now {
			delete(v.seen, tokenID)
		}
	}
	if _, exists := v.seen[claims.TokenID]; exists {
		return "", errors.New("tenant assertion replay rejected")
	}
	if len(v.seen) >= 50000 {
		return "", errors.New("tenant assertion replay cache is full")
	}
	v.seen[claims.TokenID] = claims.Expires
	digest := sha256.Sum256([]byte(claims.TenantID))
	return fmt.Sprintf("%x", digest[:]), nil
}

func validAssertionText(value string, max int) bool {
	if value == "" || len(value) > max {
		return false
	}
	for _, char := range value {
		if unicode.IsSpace(char) {
			return false
		}
	}
	return true
}
