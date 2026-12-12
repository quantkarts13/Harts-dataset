import React, { createContext, useContext, useState } from 'react';

interface ToastItem {
  id: number;
  type: 'success' | 'error' | 'info';
  message: string;
}

const ToastContext = createContext<{ notify: (message: string, type?: 'success' | 'error' | 'info') => void } | null>(null);

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [toasts, setToasts] = useState<ToastItem[]>([]);

  function notify(message: string, type: 'success' | 'error' | 'info' = 'info') {
    const id = Date.now() + Math.random();
    setToasts((prev) => [...prev, { id, type, message }]);
    setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 4200);
  }

  return (
    <ToastContext.Provider value={{ notify }}>
      {children}
      <div style={{ position: 'fixed', bottom: 20, right: 20, zIndex: 999, display: 'flex', flexDirection: 'column', gap: 8, maxWidth: 360 }}>
        {toasts.map((t) => (
          <div
            key={t.id}
            className={`alert ${t.type === 'error' ? 'alert-error' : t.type === 'success' ? 'badge-success' : 'alert-info'}`}
            style={{ boxShadow: '0 10px 26px rgba(15, 23, 42, 0.16)', background: t.type === 'error' ? '#fef2f2' : t.type === 'success' ? '#ecfdf5' : '#eef2ff' }}
          >
            {t.message}
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast() {
  const ctx = useContext(ToastContext);
  if (!ctx) throw new Error('useToast must be used within ToastProvider');
  return ctx;
}

