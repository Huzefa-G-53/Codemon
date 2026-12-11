"use client";

import { create } from "zustand";
import { registerUser } from "@/lib/api";
import {
  ACTIVE_USER_STORAGE_KEY,
  type ActiveSessionUser,
  getStoredActiveUser,
  getStoredActiveUsername,
  setStoredActiveUser,
} from "@/lib/authStorage";
import { notifyActiveUserSwitch } from "@/lib/persistence";

export {
  ACTIVE_USER_STORAGE_KEY,
  type ActiveSessionUser,
  getStoredActiveUser,
  getStoredActiveUsername,
  setStoredActiveUser,
};

interface AuthStoreState {
  activeUser: ActiveSessionUser | null;
  hydrated: boolean;
  hydrateFromStorage: () => void;
  setActiveUser: (user: ActiveSessionUser) => void;
  register: (payload: {
    username: string;
    display_name: string;
    password: string;
    tagline?: string;
    default_language?: string;
  }) => Promise<ActiveSessionUser>;
  clearActiveUser: () => void;
}

export const useAuthStore = create<AuthStoreState>((set, get) => ({
  activeUser: null,
  hydrated: false,

  hydrateFromStorage: () => {
    const stored = getStoredActiveUser();
    set({ activeUser: stored, hydrated: true });
  },

  setActiveUser: (user: ActiveSessionUser) => {
    const prevUsername = get().activeUser?.username?.toLowerCase() ?? null;
    const nextUsername = user.username.toLowerCase();
    if (prevUsername !== nextUsername) {
      if (typeof window !== "undefined") {
        try {
          window.localStorage.removeItem("codemon:solved_questions");
        } catch {
          // Ignore storage errors
        }
      }
      setStoredActiveUser(user);
      set({ activeUser: user, hydrated: true });
      notifyActiveUserSwitch(prevUsername, nextUsername);
      return;
    }
    setStoredActiveUser(user);
    set({ activeUser: user, hydrated: true });
  },

  register: async (payload) => {
    const auth = await registerUser(payload);
    const sessionUser: ActiveSessionUser = {
      id: auth.user.id,
      username: auth.user.username,
      display_name: auth.user.display_name || auth.user.username,
      tagline: auth.user.tagline || "",
      unlock_all: Boolean(auth.user.unlock_all),
      default_language: auth.user.default_language || "cpp",
      elo_rating: auth.user.elo_rating,
      xp: auth.user.xp ?? 0,
      is_guest: auth.user.is_guest,
    };
    get().setActiveUser(sessionUser);
    return sessionUser;
  },

  clearActiveUser: () => {
    const prevUsername = get().activeUser?.username?.toLowerCase() ?? null;
    setStoredActiveUser(null);
    if (typeof window !== "undefined") {
      try {
        window.localStorage.removeItem("codemon:solved_questions");
      } catch {
        // Ignore storage errors
      }
    }
    set({ activeUser: null, hydrated: true });
    notifyActiveUserSwitch(prevUsername, null);
  },
}));
