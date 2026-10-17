import * as Dialog from '@radix-ui/react-dialog'
import { useState, type ReactNode } from 'react'
import { ModalPortalContext } from '../lib/modal-context'

export function Modal({
  title,
  className,
  onClose,
  children,
}: {
  title: string
  className: string
  onClose: () => void
  children: ReactNode
}) {
  const [portalRoot, setPortalRoot] = useState<HTMLDivElement | null>(null)
  const [opener] = useState(() => document.activeElement as HTMLElement | null)
  return (
    <Dialog.Root
      open
      onOpenChange={(open) => {
        if (!open) onClose()
      }}
    >
      <Dialog.Portal>
        <Dialog.Overlay className="sheet-backdrop">
          <Dialog.Content
            ref={setPortalRoot}
            className={'sheet ' + className}
            aria-describedby={undefined}
            onOpenAutoFocus={(event) => {
              event.preventDefault()
              ;(event.target as HTMLElement).focus()
            }}
            onCloseAutoFocus={(event) => {
              event.preventDefault()
              if (opener?.isConnected && !opener.matches(':disabled'))
                opener.focus()
              else
                document
                  .querySelector<HTMLElement>(
                    '.checkout-recovery button, .tab-button.active',
                  )
                  ?.focus()
            }}
            onInteractOutside={(event) => {
              event.preventDefault()
              onClose()
            }}
            onEscapeKeyDown={(event) => {
              event.preventDefault()
              if (!portalRoot?.querySelector('.photo-viewer')) onClose()
            }}
          >
            <Dialog.Title className="sr-only">{title}</Dialog.Title>
            <ModalPortalContext.Provider value={portalRoot}>
              {children}
            </ModalPortalContext.Provider>
          </Dialog.Content>
        </Dialog.Overlay>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
