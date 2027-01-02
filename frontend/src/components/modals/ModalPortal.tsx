import { useEffect, useRef, type ReactNode } from "react";
import { createPortal } from "react-dom";

interface ModalPortalProps {
  children: ReactNode;
  /** Called when Escape is pressed while this is the top dialog. Guard unsaved input here. */
  onEscape?: () => void;
}

// Open modals, oldest first. Only the last one handles the keyboard.
const openModals: symbol[] = [];
let previousBodyOverflow = "";

export default function ModalPortal({ children, onEscape }: ModalPortalProps) {
  const onEscapeRef = useRef(onEscape);
  useEffect(() => { onEscapeRef.current = onEscape; });

  useEffect(() => {
    const previousActiveElement = document.activeElement instanceof HTMLElement
      ? document.activeElement
      : null;
    if (openModals.length === 0) {
      previousBodyOverflow = document.body.style.overflow;
    }
    const modal = Symbol("modal");
    openModals.push(modal);
    document.body.style.overflow = "hidden";
    const modalOverlays = document.body.querySelectorAll<HTMLElement>(".jurisguard-modal-overlay");
    const focusTarget = modalOverlays[modalOverlays.length - 1];

    if (focusTarget) {
      focusTarget.tabIndex = -1;
      focusTarget.focus({ preventScroll: true });
    }

    const handleKeyDown = (event: KeyboardEvent) => {
      if (openModals[openModals.length - 1] !== modal) return;
      // A native <dialog>, such as a confirmation, keeps focus inside itself.
      if (document.querySelector("dialog:modal")) return;
      if (event.key === "Escape" && !event.defaultPrevented && onEscapeRef.current) {
        // Otherwise the same key press would also cancel a confirmation opened here.
        event.preventDefault();
        onEscapeRef.current();
        return;
      }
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
      openModals.splice(openModals.indexOf(modal), 1);
      if (openModals.length === 0) {
        document.body.style.overflow = previousBodyOverflow;
      }
      previousActiveElement?.focus({ preventScroll: true });
    };
  }, []);

  return createPortal(children, document.body);
}
