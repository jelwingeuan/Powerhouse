import type { RefObject } from "react";
import { Menu, MenuItem, Popover } from "react-aria-components";
import { look, LOOKS, useLook, type Look } from "./look";

/** The two looks, the one in use ticked. Switching is instant: the layout remounts, but Today keeps its table and the Connect moomoo card. */
export default function LookMenu({ trigger, onClose }: { trigger: RefObject<HTMLElement | null>; onClose: () => void }) {
  return (
    <Popover className="look-menu" placement="right bottom" triggerRef={trigger} isOpen onOpenChange={(open) => !open && onClose()}>
      <Menu aria-label="Look" autoFocus="first" selectionMode="single" disallowEmptySelection selectedKeys={[useLook()]} onAction={(k) => look.set(k as Look)} onClose={onClose}>
        {LOOKS.map((l) => (
          <MenuItem key={l.id} id={l.id}>
            {l.name}
          </MenuItem>
        ))}
      </Menu>
    </Popover>
  );
}
