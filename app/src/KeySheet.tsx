import { Button, Dialog, Heading, Modal, ModalOverlay } from "react-aria-components";
import { Keys } from "./Keys";

/** The ? sheet: every key, in words. Esc, Close or a click outside closes it. */
export default function KeySheet({ onClose }: { onClose: () => void }) {
  return (
    <ModalOverlay className="sheet-under" isOpen onOpenChange={(open) => !open && onClose()} isDismissable>
      <Modal className="sheet">
        <Dialog aria-label="Keyboard">
          <Heading slot="title" className="section-title">
            Keyboard <span className="sub">Every action works without a pointer</span>
          </Heading>
          <Keys />
          <div className="sheet-foot">
            <Button className="action" slot="close" autoFocus>
              Close
            </Button>
          </div>
        </Dialog>
      </Modal>
    </ModalOverlay>
  );
}
