type Hop = { from: string; to: string; fare: number; active?: boolean };

function summarize(hops: Hop[]): string {
  const best = new Map<string, number>();
  for (const hop of hops) {
    if (hop.active === false) continue;
    const key = hop.from + "/" + hop.to;
    const previous = best.get(key);
    if (!previous || hop.fare < previous) {
      best.set(key, hop.fare);
    }
  }
  const total = [...best.values()].reduce((a, b) => a + b, 0);
  return best.size + "@" + total;
}

const probes: Record<string, Hop[]> = {
  civic: [
    { from: "a", to: "b", fare: 0 },
    { from: "a", to: "b", fare: 6 },
  ],
  harbor: [
    { from: "a/b", to: "c", fare: 8 },
    { from: "a", to: "b/c", fare: 5 },
  ],
  parks: [
    { from: "a", to: "b", fare: 7 },
    { from: "a", to: "b", fare: 4, active: false },
    { from: "b", to: "a", fare: 1 },
  ],
  ridge: [
    { from: "a", to: "b", fare: 6 },
    { from: "a", to: "b", fare: 0 },
  ],
};

for (const [label, hops] of Object.entries(probes)) {
  console.log(label + "=" + summarize(hops));
}
