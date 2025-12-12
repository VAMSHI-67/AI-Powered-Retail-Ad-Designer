import { motion } from 'framer-motion';
import { useArcStore } from '../store';
import { ComplianceReport } from '../types';

interface Props {
  onValidate: () => Promise<void>;
  onAutoFix: (report?: ComplianceReport) => void;
}

export function CompliancePanel({ onValidate, onAutoFix }: Props) {
  const compliance = useArcStore((s) => s.compliance);
  const loading = useArcStore((s) => s.loadingMessage);

  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-center justify-between">
        <div>
          <p className="text-white font-semibold">Compliance Score</p>
          <p className="text-textSecondary text-xs">Check Tesco-style rules</p>
        </div>
        <motion.div whileHover={{ scale: 1.02 }} whileTap={{ scale: 0.98 }}>
          <button className="button-cta" onClick={() => onValidate()} disabled={!!loading}>
            {loading ? 'Validating...' : 'Run Checker'}
          </button>
        </motion.div>
      </div>
      {compliance ? (
        <div className="glass-panel rounded-xl p-3 border border-white/10">
          <div className="flex items-center justify-between text-sm">
            <span className="text-textSecondary">Score</span>
            <span className="font-bold text-white">{Math.round(compliance.score * 100)}%</span>
          </div>
          <div className="mt-2 space-y-2 max-h-40 overflow-y-auto pr-1">
            {compliance.issues.map((issue) => (
              <div key={issue.id} className="flex items-start justify-between gap-3">
                <span className="text-xs text-textSecondary">{issue.message}</span>
                <span className={`text-xs font-semibold ${issue.severity === 'error' ? 'text-danger' : issue.severity === 'warning' ? 'text-warning' : 'text-textSecondary'}`}>
                  {issue.severity}
                </span>
              </div>
            ))}
          </div>
          <div className="mt-3 flex justify-end">
            <button className="text-accent text-sm" onClick={() => onAutoFix(compliance)}>
              Auto-Fix {compliance.autoFixes.length ? `(${compliance.autoFixes.length})` : ''}
            </button>
          </div>
        </div>
      ) : (
        <p className="text-textSecondary text-sm">No report yet. Run checker to see issues.</p>
      )}
    </div>
  );
}
