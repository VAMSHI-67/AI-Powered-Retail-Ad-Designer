import React, { useRef } from 'react';
import { motion } from 'framer-motion';
import { useArcStore } from '../store';
import { removeBackground } from '../api';

interface Props {
  label: string;
  accept: string;
  field: 'packshot' | 'logo' | 'background';
}

export function AssetUploader({ label, accept, field }: Props) {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const setAssets = useArcStore((s) => s.setAssets);
  const value = useArcStore((s) => s[field]);

  const handleFile = async (file: File) => {
    if (field === 'packshot') {
      try {
        useArcStore.getState().setLoading?.('Removing background...');
        const bgRemoved = await removeBackground(file);
        setAssets({ packshot: bgRemoved, brandLogo: useArcStore.getState().logo });
      } catch (e) {
        const reader = new FileReader();
        reader.onload = () => setAssets({ packshot: reader.result as string });
        reader.readAsDataURL(file);
      } finally {
        useArcStore.getState().setLoading?.(undefined);
      }
      return;
    }

    const reader = new FileReader();
    reader.onload = () => {
      setAssets({ [field]: reader.result as string });
    };
    reader.readAsDataURL(file);
  };

  return (
    <motion.div
      className="glass-panel rounded-xl p-3 border border-white/5 cursor-pointer"
      onClick={() => inputRef.current?.click()}
      whileHover={{ scale: 1.01 }}
      whileTap={{ scale: 0.99 }}
    >
      <div className="flex items-center justify-between gap-3">
        <div>
          <p className="text-white font-semibold">{label}</p>
          <p className="text-textSecondary text-xs">Click to upload</p>
        </div>
        <div className="w-14 h-14 rounded-lg overflow-hidden bg-white/5 border border-white/10">
          {value ? <img src={value} alt={label} className="w-full h-full object-cover" /> : <div className="w-full h-full" />}
        </div>
      </div>
      <input
        ref={inputRef}
        type="file"
        accept={accept}
        hidden
        onChange={(e: React.ChangeEvent<HTMLInputElement>) => {
          const file = e.target.files?.[0];
          if (file) handleFile(file);
        }}
      />
    </motion.div>
  );
}
