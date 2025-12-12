import { motion } from 'framer-motion';
import { ReactNode } from 'react';

interface Props {
  title: string;
  actions?: ReactNode;
  children: ReactNode;
}

export function PanelCard({ title, actions, children }: Props) {
  return (
    <motion.div
      className="glass-panel rounded-2xl p-4 flex flex-col gap-3 border border-white/5"
      initial={{ opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.25 }}
    >
      <div className="flex items-center justify-between">
        <h3 className="font-display text-lg text-white">{title}</h3>
        {actions}
      </div>
      {children}
    </motion.div>
  );
}
