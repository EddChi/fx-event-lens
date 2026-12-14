export default function ImpactBadge({ impact }: { impact: string }) {
  return <span className={`impact impact-${impact}`}>{impact}</span>;
}
