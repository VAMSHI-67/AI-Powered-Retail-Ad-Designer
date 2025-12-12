import { motion } from 'framer-motion';

export function TopBar() {
  return (
    <div className="glass-panel rounded-2xl p-3 flex items-center justify-between border border-white/5">
      <div>
        <p className="text-xs text-textSecondary uppercase tracking-[0.2em]">ARC Builder</p>
        <h1 className="text-xl font-display text-white">AI-Powered Retail Ad Designer</h1>
      </div>
      <div className="flex gap-2">
        <motion.button whileHover={{ scale: 1.02 }} whileTap={{ scale: 0.98 }} className="glass-panel px-3 py-2 rounded-lg border border-white/10 text-sm text-white">
          Undo
        </motion.button>
        <motion.button whileHover={{ scale: 1.02 }} whileTap={{ scale: 0.98 }} className="glass-panel px-3 py-2 rounded-lg border border-white/10 text-sm text-white">
          Redo
        </motion.button>
        <motion.button whileHover={{ scale: 1.02 }} whileTap={{ scale: 0.98 }} className="glass-panel px-3 py-2 rounded-lg border border-white/10 text-sm text-white">
          Help
        </motion.button>
      </div>
    </div>
  );
}
