type OidcConfig = { enabled: boolean; issuer?: string; client_id?: string; redirect_uri?: string; scopes?: string[] };
type Discovery = { issuer: string; authorization_endpoint: string; token_endpoint: string; jwks_uri: string };
let config: OidcConfig | undefined;
let accessToken: string | undefined;
const key = "aetherstack.oidc.transaction";
const b64url = (bytes: Uint8Array) => btoa(String.fromCharCode(...bytes)).replaceAll("+", "-").replaceAll("/", "_").replaceAll("=", "");
const random = (size = 32) => b64url(crypto.getRandomValues(new Uint8Array(size)));
async function discovery(): Promise<Discovery> {
  if (!config?.issuer) throw Error("OIDC issuer is not configured");
  const issuer = config.issuer.replace(/\/$/, "");
  const response = await fetch(issuer + "/.well-known/openid-configuration");
  if (!response.ok) throw Error("Unable to load identity provider configuration");
  const value = await response.json() as Discovery;
  if (value.issuer.replace(/\/$/, "") !== issuer) throw Error("Identity provider issuer mismatch");
  for (const endpoint of [value.authorization_endpoint, value.token_endpoint, value.jwks_uri]) {
    if (new URL(endpoint).protocol !== "https:") throw Error("Identity provider endpoints must use HTTPS");
  }
  return value;
}
function decodeClaims(token: string): Record<string, unknown> {
  const part = token.split(".")[1];
  if (!part) throw Error("Identity provider returned an invalid ID token");
  return JSON.parse(atob(part.replaceAll("-", "+").replaceAll("_", "/")));
}
async function verifyIdToken(token: string, provider: Discovery, expectedNonce: string) {
  const [encodedHeader, encodedClaims, encodedSignature] = token.split(".");
  if (!encodedHeader || !encodedClaims || !encodedSignature) throw Error("Identity provider returned an invalid ID token");
  const header = JSON.parse(atob(encodedHeader.replaceAll("-", "+").replaceAll("_", "/"))) as { alg?: string; kid?: string };
  if (header.alg !== "RS256" || !header.kid) throw Error("Identity provider ID token must use a registered RS256 key");
  const keysResponse = await fetch(provider.jwks_uri);
  if (!keysResponse.ok) throw Error("Unable to load identity provider signing keys");
  const keys = await keysResponse.json() as { keys?: JsonWebKey[] };
  const jwk = keys.keys?.find((item) => (item as JsonWebKey & { kid?: string }).kid === header.kid);
  if (!jwk) throw Error("Identity provider signing key was not found");
  const publicKey = await crypto.subtle.importKey("jwk", jwk, { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" }, false, ["verify"]);
  const signature = Uint8Array.from(atob(encodedSignature.replaceAll("-", "+").replaceAll("_", "/")), (char) => char.charCodeAt(0));
  const valid = await crypto.subtle.verify("RSASSA-PKCS1-v1_5", publicKey, signature, new TextEncoder().encode(encodedHeader + "." + encodedClaims));
  if (!valid) throw Error("Identity provider ID token signature was invalid");
  const claims = decodeClaims(token), now = Math.floor(Date.now() / 1000), aud = claims.aud;
  if (claims.iss !== config?.issuer || claims.nonce !== expectedNonce || !(aud === config?.client_id || Array.isArray(aud) && aud.includes(config?.client_id)) || Array.isArray(aud) && aud.length > 1 && claims.azp !== config?.client_id || typeof claims.exp !== "number" || claims.exp <= now || typeof claims.iat !== "number" || claims.iat > now + 60 || claims.nbf !== undefined && (typeof claims.nbf !== "number" || claims.nbf > now + 5) || typeof claims.sub !== "string") {
    throw Error("OIDC ID token claims did not match this login");
  }
}
export async function initializeOidc(): Promise<boolean> {
  if (!import.meta.env.DEV && !document.querySelector('meta[name="workbench-api"]')) return false;
  let response: Response;
  try {
    response = await fetch(import.meta.env.BASE_URL + "api/v1/auth/config");
  } catch (error) {
    if (import.meta.env.DEV) return false;
    throw error;
  }
  if (!response.ok) throw Error("Unable to load browser authentication configuration");
  config = await response.json() as OidcConfig;
  if (!config.enabled) return false;
  const params = new URLSearchParams(location.search);
  if (params.has("code") || params.has("error")) {
    // Remove credentials/state from browser history even when validation fails.
    history.replaceState(null, "", location.pathname + location.hash);
    const transaction = sessionStorage.getItem(key);
    sessionStorage.removeItem(key);
    if (params.has("error") || !transaction) throw Error("OIDC sign-in was rejected or expired");
    const saved = JSON.parse(transaction) as { state: string; verifier: string; nonce: string };
    if (params.get("state") !== saved.state || !params.get("code")) throw Error("OIDC state validation failed");
    const provider = await discovery();
    const tokenResponse = await fetch(provider.token_endpoint, { method: "POST", headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: new URLSearchParams({ grant_type: "authorization_code", client_id: config.client_id!, redirect_uri: config.redirect_uri!, code: params.get("code")!, code_verifier: saved.verifier }) });
    if (!tokenResponse.ok) throw Error("OIDC code exchange failed");
    const tokens = await tokenResponse.json() as { access_token?: string; id_token?: string; token_type?: string };
    if (!tokens.access_token || !tokens.id_token || tokens.token_type?.toLowerCase() !== "bearer") throw Error("OIDC response omitted required tokens");
    await verifyIdToken(tokens.id_token, provider, saved.nonce);
    accessToken = tokens.access_token;
  }
  return true;
}
export function bearerToken() { return accessToken; }
export function signOut() { accessToken = undefined; }
export function expireSession() {
  accessToken = undefined;
  window.dispatchEvent(new Event("aetherstack:auth-expired"));
}
export async function signIn() {
  if (!config?.enabled || !config.client_id || !config.redirect_uri) throw Error("OIDC browser client is not configured");
  const provider = await discovery();
  const verifier = random(48), state = random(), nonce = random();
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(verifier));
  sessionStorage.setItem(key, JSON.stringify({ state, verifier, nonce }));
  const url = new URL(provider.authorization_endpoint);
  url.search = new URLSearchParams({ client_id: config.client_id, redirect_uri: config.redirect_uri, response_type: "code", scope: (config.scopes ?? ["openid"]).join(" "), state, nonce, code_challenge: b64url(new Uint8Array(digest)), code_challenge_method: "S256" }).toString();
  location.assign(url);
}
