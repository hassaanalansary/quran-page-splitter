/** Stands in for `cloudflare:workers`: the two base classes only keep what they are given. */
export class DurableObject<Env> {
  constructor(
    protected ctx: unknown,
    protected env: Env,
  ) {}
}

export class WorkerEntrypoint<Env> {
  constructor(
    protected ctx: unknown,
    protected env: Env,
  ) {}
}
