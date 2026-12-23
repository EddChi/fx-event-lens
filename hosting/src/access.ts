// Checks that a request came through Cloudflare Access, i.e. that someone signed in.
// Access adds a signed token to every request it lets through. Checking it here as well
// means the site stays shut if Access is ever switched off or not set up yet.

import { createRemoteJWKSet, jwtVerify, type JWTVerifyGetKey } from "jose";

export interface AccessSettings {
  ACCESS_TEAM_DOMAIN?: string; // https://<team>.cloudflareaccess.com
  ACCESS_AUD?: string; // the Access application's audience tag
}

const keySets = new Map<string, JWTVerifyGetKey>();

function keysFor(teamDomain: string): JWTVerifyGetKey {
  let keys = keySets.get(teamDomain);
  if (!keys) {
    keys = createRemoteJWKSet(new URL(`${teamDomain}/cdn-cgi/access/certs`));
    keySets.set(teamDomain, keys);
  }
  return keys;
}

/** Null when the request may go on, otherwise the reason it may not. */
export async function refusal(
  request: Request,
  settings: AccessSettings,
  keys?: JWTVerifyGetKey,
): Promise<string | null> {
  const { ACCESS_TEAM_DOMAIN: teamDomain, ACCESS_AUD: audience } = settings;
  if (!teamDomain || !audience) return "Sign-in is not set up yet. See docs/hosting.md.";
  const token = request.headers.get("cf-access-jwt-assertion");
  if (!token) return "Sign in through Cloudflare Access first.";
  try {
    await jwtVerify(token, keys ?? keysFor(teamDomain), { issuer: teamDomain, audience });
    return null;
  } catch {
    return "The Cloudflare Access sign-in is not valid. Reload the page to sign in again.";
  }
}
