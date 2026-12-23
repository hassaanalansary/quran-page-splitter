/** Whether the request carries `Authorization: Bearer <token>`, compared in constant time. */
export function hasTestToken(request: Request, token: string): boolean {
  const encoder = new TextEncoder();
  const sent = encoder.encode(request.headers.get("Authorization") ?? "");
  const expected = encoder.encode(`Bearer ${token}`);
  return sent.byteLength === expected.byteLength && crypto.subtle.timingSafeEqual(sent, expected);
}
