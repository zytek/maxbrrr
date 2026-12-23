type Offer = { sku: string; cents: number; visible: boolean };

function shortlist(offers: Offer[], limit: number): string {
  const groups = new Map<string, number[]>();
  for (const { sku, cents, visible } of offers) {
    if (!visible) continue;
    const group = groups.get(sku) ?? [];
    group.push(cents);
    groups.set(sku, group);
  }
  const lines: string[] = [];
  for (const [sku, group] of groups) {
    group.sort();
    lines.push(sku + ":" + group.slice(0, limit).join(","));
  }
  return lines.join("|");
}

const probes: Record<string, Offer[]> = {
  market: [
    { sku: "fig", cents: 90, visible: true },
    { sku: "fig", cents: 20, visible: true },
    { sku: "fig", cents: 5, visible: false },
  ],
  stall: [
    { sku: "egg", cents: 9, visible: true },
    { sku: "egg", cents: 12, visible: true },
    { sku: "egg", cents: 100, visible: true },
    { sku: "tea", cents: 7, visible: true },
  ],
  cafe: [
    { sku: "bun", cents: 0, visible: true },
    { sku: "bun", cents: 20, visible: true },
    { sku: "bun", cents: 20, visible: true },
  ],
};

for (const [label, offers] of Object.entries(probes)) {
  console.log(label + "=" + shortlist(offers, 2));
}
