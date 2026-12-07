package main

import (
	"crypto/hmac"
	"crypto/sha256"
	"encoding/base64"
	"encoding/json"
	"strings"
	"testing"
	"time"
)

func mintTestTenantAssertion(secret, audience string, issuedAt, expires int64, jti string) string {
	return mintTestTenantAssertionForTenant(secret, audience, issuedAt, expires, jti, "tenant-a")
}

func mintTestTenantAssertionForTenant(secret, audience string, issuedAt, expires int64, jti, tenant string) string {
	header, _ := json.Marshal(map[string]string{"alg": "HS256", "typ": "JWT"})
	claims, _ := json.Marshal(map[string]any{
		"iss": "aetherstack-workbench", "aud": audience, "sub": "test-user",
		"tenant_id": tenant, "iat": issuedAt, "exp": expires, "jti": jti,
	})
	input := base64.RawURLEncoding.EncodeToString(header) + "." + base64.RawURLEncoding.EncodeToString(claims)
	mac := hmac.New(sha256.New, []byte(secret))
	_, _ = mac.Write([]byte(input))
	return input + "." + base64.RawURLEncoding.EncodeToString(mac.Sum(nil))
}

func TestTenantAssertionVerifierRejectsExpiredWrongAudienceMalformedAndReplay(t *testing.T) {
	secret := strings.Repeat("s", 48)
	now := time.Now().Unix()
	tests := []struct {
		name  string
		token string
	}{
		{name: "expired", token: mintTestTenantAssertion(secret, "aetherstack-router", now-80, now-20, strings.Repeat("e", 24))},
		{name: "wrong audience", token: mintTestTenantAssertion(secret, "aetherstack-guardrails", now, now+30, strings.Repeat("w", 24))},
		{name: "malformed", token: "bad.token"},
	}
	for _, test := range tests {
		t.Run(test.name, func(t *testing.T) {
			verifier := newTenantAssertionVerifier(secret, "aetherstack-router")
			if err := verifier.Verify(test.token); err == nil {
				t.Fatal("invalid assertion was accepted")
			}
		})
	}
	verifier := newTenantAssertionVerifier(secret, "aetherstack-router")
	valid := mintTestTenantAssertion(secret, "aetherstack-router", now, now+30, strings.Repeat("j", 24))
	if err := verifier.Verify(valid); err != nil {
		t.Fatalf("valid assertion rejected: %v", err)
	}
	if err := verifier.Verify(valid); err == nil {
		t.Fatal("replayed assertion was accepted")
	}
}
