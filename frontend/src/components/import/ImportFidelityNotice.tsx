import { AlertTriangle, CheckCircle2 } from 'lucide-react';
import type { ExcelImportFidelity } from '@/lib/types';

interface ImportFidelityNoticeProps {
  fidelity: ExcelImportFidelity;
}

export function ImportFidelityNotice({ fidelity }: ImportFidelityNoticeProps) {
  const isLegacy = fidelity.status === 'LEGACY_DISPLAY_ONLY' || !fidelity.roundtrip_metadata_present;

  return (
    <section
      className="tt-import-fidelity"
      data-status={isLegacy ? 'legacy' : 'canonical'}
      role="status"
      aria-live="polite"
      aria-atomic="true"
      aria-label="Workbook import fidelity"
    >
      {isLegacy ? (
        <AlertTriangle className="tt-import-fidelity-icon" aria-hidden="true" />
      ) : (
        <CheckCircle2 className="tt-import-fidelity-icon" aria-hidden="true" />
      )}
      <div>
        <h2 className="tt-import-fidelity-title">
          {isLegacy ? 'Legacy display import: not lossless' : 'Round-trip metadata verified'}
        </h2>
        {isLegacy ? (
          <p className="tt-import-fidelity-copy">
            This workbook has no hidden session metadata. Stable session IDs and declared multi-period spans cannot be recovered; faculty and co-faculty detail may also be incomplete.
          </p>
        ) : (
          <p className="tt-import-fidelity-copy">
            The workbook includes session metadata used to preserve session IDs, faculty links, and period spans.
          </p>
        )}
        {fidelity.warnings.length > 0 && (
          <ul className="tt-import-fidelity-list">
            {fidelity.warnings.map((warning) => <li key={warning}>{warning}</li>)}
          </ul>
        )}
      </div>
    </section>
  );
}
