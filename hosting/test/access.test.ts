import { createLocalJWKSet, exportJWK, generateKeyPair, SignJWT } from "jose";
import { beforeAll, describe, expect, it } from "vitest";

import { refusal } from "../src/access";

const settings = { ACCESS_TEAM_DOMAIN: "https://team.cloudflareaccess.com", ACCESS_AUD: "aud-1" };

type Keys = Awaited<ReturnType<typeof generateKeyPair>>;
let ours: Keys;
let theirs: Keys;
let jwks: ReturnType<typeof createLocalJWKSet>;

beforeAll(async () => {
  ours = await generateKeyPair("RS256");
  theirs = await generateKeyPair("RS256");
  jwks = createLocalJWKSet({ keys: [{ ...(await exportJWK(ours.publicKey)), alg: "RS256" }] });
});

function token({
  key = ours,
  aud = "aud-1",
  iss = settings.ACCESS_TEAM_DOMAIN,
  expires = "5m",
} = {}) {
  return new SignJWT({ email: "someone@example.com" })
    .setProtectedHeader({ alg: "RS256" })
    .setIssuer(iss)
    .setAudience(aud)
    .setIssuedAt()
    .setExpirationTime(expires)
    .sign(key.privateKey);
}

function request(jwt?: string) {
  return new Request("https://site.example/", {
    headers: jwt ? { "cf-access-jwt-assertion": jwt } : {},
  });
}

describe("refusal", () => {
  it("lets a valid sign-in through", async () => {
    expect(await refusal(request(await token()), settings, jwks)).toBeNull();
  });

  it("refuses everything until sign-in is set up", async () => {
    const good = request(await token());
    expect(await refusal(good, {}, jwks)).toContain("not set up");
    expect(await refusal(good, { ...settings, ACCESS_AUD: "" }, jwks)).toContain("not set up");
  });

  it("refuses a request with no token", async () => {
    expect(await refusal(request(), settings, jwks)).toContain("Sign in");
  });

  it.each([
    ["signed by another key", () => token({ key: theirs })],
    ["for another application", () => token({ aud: "aud-2" })],
    ["from another team", () => token({ iss: "https://other.cloudflareaccess.com" })],
    ["that has expired", () => token({ expires: "-1m" })],
    ["that is not a token", async () => "nonsense"],
  ])("refuses a token %s", async (_name, make) => {
    expect(await refusal(request(await make()), settings, jwks)).toContain("not valid");
  });
});
