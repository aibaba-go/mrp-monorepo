import { call } from "@mrp/api-client";
import { useQueryClient } from "@tanstack/react-query";

/** Sends a change to something of a list, then reads the list again: after a success before the
 * dialog closes, and also after a refusal, as somebody else may have changed the list. */
export function useSend(list: string[]) {
  const queryClient = useQueryClient();
  return async <T>(request: Parameters<typeof call<T>>[0]): Promise<T> => {
    const refresh = () => queryClient.invalidateQueries({ queryKey: list });
    try {
      const result = await call(request);
      await refresh();
      return result;
    } catch (error) {
      void refresh();
      throw error;
    }
  };
}
