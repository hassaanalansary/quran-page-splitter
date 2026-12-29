/** What compose/production/django/start-container-job and Django's settings read. There is no
 *  POSTGRES_HOST: that is this container's own end of the tunnel, and the script sets it. */
export function buildJobEnv(env: Env, jobId: string): Record<string, string> {
  return {
    JOB_ID: jobId,

    DATABASE_TUNNEL_HOSTNAME: env.DATABASE_TUNNEL_HOSTNAME,
    TUNNEL_SERVICE_TOKEN_ID: env.TUNNEL_SERVICE_TOKEN_ID,
    TUNNEL_SERVICE_TOKEN_SECRET: env.TUNNEL_SERVICE_TOKEN_SECRET,
    POSTGRES_PORT: "5432",
    POSTGRES_DB: env.POSTGRES_DB,
    // Reads and writes rows, and cannot change a table (compose/production/postgres/).
    POSTGRES_USER: "satr_jobs",
    POSTGRES_PASSWORD: env.POSTGRES_PASSWORD,

    FILES_IN_R2: "true",
    R2_ENDPOINT_URL: env.R2_ENDPOINT_URL,
    R2_ACCESS_KEY_ID: env.R2_ACCESS_KEY_ID,
    R2_SECRET_ACCESS_KEY: env.R2_SECRET_ACCESS_KEY,
    R2_BUCKET_NAME: env.R2_BUCKET_NAME,
    R2_PUBLIC_DOMAIN: env.R2_PUBLIC_DOMAIN,

    SECRET_KEY: env.SECRET_KEY,
    DEBUG: "False",
    CACHE_URL: "locmemcache://",
    OPENCV_ACCEL: "cpu",
  };
}
