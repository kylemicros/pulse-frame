export class DuplicateCspDirective extends Error {
  constructor(name: string) {
    super(`CSP_DUPLICATE_DIRECTIVE: the policy names ${name} more than once, and browsers keep only the first`);
  }
}

export function parsePolicy(policy: string): Record<string, string[]> {
  const parsed: Record<string, string[]> = {};
  for (const directive of policy.split(';')) {
    const [name, ...sources] = directive.trim().split(/\s+/);
    if (name === '') {
      continue;
    }
    const key = name.toLowerCase();
    if (key in parsed) {
      throw new DuplicateCspDirective(key);
    }
    parsed[key] = sources.toSorted();
  }
  return parsed;
}

export const BUILT_POLICY: Record<string, string[]> = {
  'default-src': ["'self'"],
  'connect-src': ['ws://127.0.0.1:8000'],
  'img-src': ["'self'", 'blob:', 'data:'],
  'media-src': ["'self'", 'blob:'],
  'style-src': ["'self'"],
  'script-src': ["'self'"],
  'object-src': ["'none'"],
  'base-uri': ["'none'"],
  'form-action': ["'none'"],
};

export const DEV_POLICY_WITHOUT_NONCE: Record<string, string[]> = {
  ...BUILT_POLICY,
  'connect-src': ["'self'", ...BUILT_POLICY['connect-src']],
};

const NONCE_SOURCE = /^'nonce-([A-Za-z0-9+/_=-]+)'$/;

export function nonceSources(policy: Record<string, string[]>): Record<string, string[]> {
  return Object.fromEntries(
    Object.entries(policy)
      .map(([name, sources]) => [name, sources.flatMap((source) => NONCE_SOURCE.exec(source)?.[1] ?? [])])
      .filter(([, nonces]) => nonces.length > 0),
  );
}

export function withoutNonces(policy: Record<string, string[]>): Record<string, string[]> {
  return Object.fromEntries(
    Object.entries(policy).map(([name, sources]) => [name, sources.filter((source) => !NONCE_SOURCE.test(source))]),
  );
}

export function sortedPolicy(policy: Record<string, string[]>): Record<string, string[]> {
  return Object.fromEntries(Object.entries(policy).map(([name, sources]) => [name, sources.toSorted()]));
}
