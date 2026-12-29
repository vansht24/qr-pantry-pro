export interface Owner { orgId: string; userId: number }
let owner: Owner | null = null;

export function currentOwner() {
  return owner;
}

export function setOwner(next: Owner | null) {
  owner = next;
}

export function databaseName(prefix: string, account = owner) {
  if (!account) throw new Error("Sign in before using offline storage");
  return `${prefix}:${account.orgId}:${account.userId}`;
}
