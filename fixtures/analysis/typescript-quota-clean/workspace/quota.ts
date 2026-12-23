type RequestRow = { group: string; cost: number };
type Limits = { fallback: number; overrides: Map<string, number> };

function admit(limits: Limits, requests: RequestRow[]): string {
  const left = new Map(limits.overrides);
  const granted: number[] = [];
  requests.forEach(({ group, cost }, index) => {
    const available = left.get(group) ?? limits.fallback;
    if (cost > available) return;
    left.set(group, available - cost);
    granted.push(index);
  });
  return granted.join(",");
}

const policy = { fallback: 3, overrides: new Map([["dev", 0], ["qa", 4]]) };
const probes: Record<string, RequestRow[]> = {
  deploy: [
    { group: "dev", cost: 1 },
    { group: "dev", cost: 0 },
    { group: "qa", cost: 4 },
    { group: "qa", cost: 2 },
  ],
  retry: [
    { group: "qa", cost: 6 },
    { group: "qa", cost: 3 },
    { group: "qa", cost: 1 },
  ],
  default: [
    { group: "__proto__", cost: 3 },
    { group: "ops", cost: 3 },
    { group: "__proto__", cost: 1 },
  ],
};

for (const [label, rows] of Object.entries(probes)) {
  console.log(label + "=" + admit(policy, rows));
}
