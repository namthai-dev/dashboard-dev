import { LogOut } from "lucide-react";

import { useAuth } from "../../stores/auth";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "../ui/dropdown-menu";

/** Account menu: shows the signed-in email and signs out. */
export function UserMenu() {
  const { user, signOut } = useAuth();
  const email = user?.email ?? "Account";
  const initial = email.slice(0, 1).toUpperCase();

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button
          className="user-menu__trigger"
          type="button"
          aria-label={`Account menu for ${email}`}
        >
          <span className="user-menu__avatar" aria-hidden="true">
            {initial}
          </span>
          <span className="user-menu__email" title={email}>
            {email}
          </span>
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="user-menu__content">
        <DropdownMenuLabel className="user-menu__label">
          {email}
        </DropdownMenuLabel>
        <DropdownMenuSeparator />
        <DropdownMenuItem onSelect={signOut}>
          <LogOut aria-hidden="true" />
          Sign out
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
