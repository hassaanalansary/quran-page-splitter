export type Link = "access" | "ssh";

/** The container's environment: the test's settings, and the secrets of its one link. */
export function buildContainerEnv(env: Env, link: Link, hours: number): Record<string, string> {
  const shared = {
    LINK: link,
    HOURS: String(hours),
    DB_NAME: env.DB_NAME,
    DB_PASSWORD: env.DB_PASSWORD,
  };
  if (link === "access") {
    return {
      ...shared,
      ACCESS_HOSTNAME: env.ACCESS_HOSTNAME,
      ACCESS_CLIENT_ID: env.ACCESS_CLIENT_ID,
      ACCESS_CLIENT_SECRET: env.ACCESS_CLIENT_SECRET,
    };
  }
  return {
    ...shared,
    SSH_TARGET: env.SSH_TARGET,
    SSH_HOST_KEY: env.SSH_HOST_KEY,
    SSH_PRIVATE_KEY_BASE64: env.SSH_PRIVATE_KEY_BASE64,
  };
}
