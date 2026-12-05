const ACCESS_TOKEN_KEY = "vigil.access_token";

export function getAccessToken(): string | null {
  return typeof window === "undefined" ? null : window.sessionStorage.getItem(ACCESS_TOKEN_KEY);
}

export function setAccessToken(token: string): void {
  window.sessionStorage.setItem(ACCESS_TOKEN_KEY, token);
}

export function clearAccessToken(): void {
  window.sessionStorage.removeItem(ACCESS_TOKEN_KEY);
}

export function notifyAuthenticationExpired(): void {
  window.dispatchEvent(new Event("vigil-auth-expired"));
}
