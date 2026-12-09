"use client";

import { create } from "zustand";
import {
  ACTIVE_USER_STORAGE_KEY,
  type ActiveSessionUser,
  getStoredActiveUser,
  getStoredActiveUsername,
  setStoredActiveUser,
} from "@/lib/authStorage";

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
    const prevUsername = get().activeUser?.username?.toLowerCase();
    const nextUsername = user.username.toLowerCase();
    if (prevUsername && prevUsername !== nextUsername && typeof window !== "undefined") {
      try {
        window.localStorage.removeItem("codemon:solved_questions");
      } catch {
        // Ignore storage errors
      }
    }
    setStoredActiveUser(user);
    set({ activeUser: user, hydrated: true });
  },

  clearActiveUser: () => {
    setStoredActiveUser(null);
    if (typeof window !== "undefined") {
      try {
        window.localStorage.removeItem("codemon:solved_questions");
      } catch {
        // Ignore storage errors
      }
    }
    set({ activeUser: null, hydrated: true });
  },
}));
