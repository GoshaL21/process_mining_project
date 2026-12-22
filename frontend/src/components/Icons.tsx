/** Line icons, one stroke weight, sized by the font. Decorative: the control carries the label. */
import type { ReactNode } from "react";

function Icon({ children }: { children: ReactNode }) {
  return (
    <svg className="icon" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {children}
    </svg>
  );
}

export const PlusIcon = () => <Icon><path d="M8 3.5v9M3.5 8h9" /></Icon>;
export const MinusIcon = () => <Icon><path d="M3.5 8h9" /></Icon>;
export const FitIcon = () => <Icon><path d="M2.5 6V3.5a1 1 0 0 1 1-1H6M10 2.5h2.5a1 1 0 0 1 1 1V6M13.5 10v2.5a1 1 0 0 1-1 1H10M6 13.5H3.5a1 1 0 0 1-1-1V10" /></Icon>;
export const CloseIcon = () => <Icon><path d="m4 4 8 8M12 4l-8 8" /></Icon>;
export const ChevronIcon = () => <Icon><path d="m6 3.5 4.5 4.5L6 12.5" /></Icon>;
export const FileIcon = () => <Icon><path d="M9 2H4.5a1 1 0 0 0-1 1v10a1 1 0 0 0 1 1h7a1 1 0 0 0 1-1V5.5L9 2ZM9 2v3.5h3.5" /></Icon>;
export const LeftPanelIcon = () => <Icon><rect x="2" y="3" width="12" height="10" rx="1.5" /><path d="M6 3v10" /></Icon>;
export const RightPanelIcon = () => <Icon><rect x="2" y="3" width="12" height="10" rx="1.5" /><path d="M10 3v10" /></Icon>;
export const AlertIcon = () => <Icon><path d="M8 5.5v3M8 11h.01M7.1 2.5 1.9 11.6a1 1 0 0 0 .9 1.5h10.4a1 1 0 0 0 .9-1.5L8.9 2.5a1 1 0 0 0-1.8 0Z" /></Icon>;
