import { useEffect, type ReactNode } from "react";
import { createPortal } from "react-dom";

interface ModalPortalProps {
  children: ReactNode;
}

let activeModalCount = 0;
let previousBodyOverflow = "";

export default function ModalPortal({ children }: ModalPortalProps) {
  useEffect(() => {
    const previousActiveElement = document.activeElement instanceof HTMLElement
      ? document.activeElement
      : null;
    if (activeModalCount === 0) {
      previousBodyOverflow = document.body.style.overflow;
    }
    activeModalCount += 1;
    document.body.style.overflow = "hidden";
    const modalOverlays = document.body.querySelectorAll<HTMLElement>(".jurisguard-modal-overlay");
    const focusTarget = modalOverlays[modalOverlays.length - 1];

    if (focusTarget) {
      focusTarget.tabIndex = -1;
      focusTarget.focus({ preventScroll: true });
    }

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "Tab" || !focusTarget) return;
      const focusable = Array.from(
        focusTarget.querySelectorAll<HTMLElement>(
          'a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])',
        ),
      ).filter((el) => el.offsetParent !== null);
      if (focusable.length === 0) {
        event.preventDefault();
        focusTarget.focus();
        return;
      }
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      const active = document.activeElement as HTMLElement | null;
      if (event.shiftKey) {
        if (!active || active === first || !focusTarget.contains(active)) {
          event.preventDefault();
          last.focus();
        }
      } else if (!active || active === last || !focusTarget.contains(active)) {
        event.preventDefault();
        first.focus();
      }
    };

    document.addEventListener("keydown", handleKeyDown);

    return () => {
      document.removeEventListener("keydown", handleKeyDown);
      activeModalCount = Math.max(activeModalCount - 1, 0);
      if (activeModalCount === 0) {
        document.body.style.overflow = previousBodyOverflow;
      }
      previousActiveElement?.focus({ preventScroll: true });
    };
  }, []);

  return createPortal(children, document.body);
}
