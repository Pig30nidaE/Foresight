import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useSession } from "next-auth/react";
import { notifyProfileChanged } from "@/features/dashboard/contexts/AnalysisQueueContext";
import { sessionUserKey } from "@/shared/lib/sessionUserKey";
import { backendSessionSignal } from "@/shared/lib/backendJwt";
import { updateMyProfile, uploadProfileImage } from "./api";
import { profileToken } from "./controls";
import { myProfileKey } from "./useMyProfile";
import type { MeProfile } from "./types";

type ProfilePatch = Partial<Pick<MeProfile,
  "display_name" | "country_code" | "avatar_url" | "profile_public" | "collection_public" |
  "chesscom_username" | "lichess_username"
>> & {
  customization?: Partial<MeProfile["customization"]>;
  use_site_default_avatar?: boolean;
  restore_oauth_avatar?: boolean;
};

export function useProfileUpdate() {
  const client = useQueryClient();
  const { data: session } = useSession();
  const owner = sessionUserKey(session);
  const key = myProfileKey(owner);
  return useMutation({
    onMutate: () => client.getQueryData<MeProfile>(key),
    mutationFn: async (patch: ProfilePatch | File) => {
      const session = backendSessionSignal();
      const token = await profileToken();
      const body = patch instanceof File ? { avatar_url: (await uploadProfileImage(token, patch)).url } : patch;
      session.throwIfAborted();
      return updateMyProfile(token, body);
    },
    onSuccess: (profile, input, previous) => {
      // A PATCH returns the whole profile. Only read it again if a concurrent
      // write or refresh could make this response older than the cache.
      const current = client.getQueryState<MeProfile>(key);
      if (previous?.id === profile.id && current?.data === previous
          && current.fetchStatus === "idle" && !current.isInvalidated) {
        client.setQueryData(key, profile);
      } else {
        void client.invalidateQueries({ queryKey: key });
      }
      const linked = "chesscom_username" in input || "lichess_username" in input;
      if (linked) void client.resetQueries({ queryKey: ["analysis-report"] });
      notifyProfileChanged(owner, profile.id, profile.public_id, linked);
      if ("display_name" in input || "avatar_url" in input || input instanceof File || "use_site_default_avatar" in input || "restore_oauth_avatar" in input) {
        void client.invalidateQueries({ queryKey: ["community", "forum"] });
        void client.invalidateQueries({ queryKey: ["community", "board"] });
      }
    },
  });
}
