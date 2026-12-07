// Minimal stand-in React declarations for offline type checking ONLY, used by tsconfig.offline.json
// where @types/react is not installed. Element props are untyped here, so this check is weaker than
// `npm run typecheck` with the real packages.
declare module "react" {
  export type ReactNode = any;
  export function useState<T>(initial: T | (() => T)): [T, (next: T | ((previous: T) => T)) => void];
  export function useEffect(effect: () => void | (() => void), deps?: unknown[]): void;
  export function useCallback<T extends (...args: any[]) => any>(callback: T, deps: unknown[]): T;
  export function useRef<T>(initial: T | null): { current: T | null };
  export interface Context<T> { Provider: (props: { value: T; children?: ReactNode }) => any }
  export function createContext<T>(initial: T): Context<T>;
  export function useContext<T>(context: Context<T>): T;
}
declare module "react-dom/client" {
  export function createRoot(container: Element): { render(node: any): void };
}
declare module "react/jsx-runtime" {
  export namespace JSX {
    type Element = any;
    interface IntrinsicAttributes { key?: string | number }
    interface ElementChildrenAttribute { children: {} }
    interface IntrinsicElements { [name: string]: any }
  }
  export const jsx: any;
  export const jsxs: any;
  export const Fragment: any;
}
