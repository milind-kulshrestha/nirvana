export default function VerifierDisclosureBlock({ block }) {
  const { checks_failed = [], disclosure = '', repaired = false } = block.content || {};

  return (
    <div className="rounded-lg border border-primary/40 bg-primary/5 px-4 py-3 text-sm">
      <p className="font-semibold text-primary mb-1">
        {repaired ? 'Figures re-fetched and verified' : 'Answer withheld — unverified figures'}
      </p>
      <p className="text-foreground/80 mb-2">{disclosure}</p>
      {checks_failed.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {checks_failed.map((check) => (
            <span
              key={check}
              className="inline-flex items-center rounded-full bg-primary/15 px-2 py-0.5 text-[11px] font-medium text-primary"
            >
              {check}
            </span>
          ))}
        </div>
      )}
      {repaired && (
        <p className="mt-1 text-[11px] text-success font-medium">
          Figures re-fetched and verified
        </p>
      )}
    </div>
  );
}
