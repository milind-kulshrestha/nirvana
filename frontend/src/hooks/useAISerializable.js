import { useEffect, useRef, useCallback } from 'react';
import useAIContextStore from '../stores/aiContextStore';

export function useAISerializable(componentId, serializeFn) {
  const ref = useRef(null);
  const serializeRef = useRef(serializeFn);
  const register = useAIContextStore((s) => s.registerComponent);
  const unregister = useAIContextStore((s) => s.unregisterComponent);

  useEffect(() => {
    serializeRef.current = serializeFn;
  }, [serializeFn]);

  const stableSerialize = useCallback((...args) => serializeRef.current(...args), []);

  useEffect(() => {
    register(componentId, stableSerialize, ref);
    return () => unregister(componentId);
  }, [componentId, stableSerialize, register, unregister]);

  return ref;
}
