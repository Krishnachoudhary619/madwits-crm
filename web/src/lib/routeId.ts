// The outer Next.js site can forward an RSC navigation with its transport
// suffix still attached to the dynamic segment. Keep API IDs canonical.
export function routeId(segment: string): string {
  const uuid = /^([a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12})\.rsc$/i;
  return uuid.exec(segment)?.[1] ?? segment;
}
