import { createContext, useContext } from "react";

export interface CommandPaletteContextValue {
  open: boolean;
  setOpen: (v: boolean) => void;
}

export const CommandPaletteContext = createContext<CommandPaletteContextValue>({
  open: false,
  setOpen: () => undefined,
});

export function useCommandPalette(): CommandPaletteContextValue {
  return useContext(CommandPaletteContext);
}
