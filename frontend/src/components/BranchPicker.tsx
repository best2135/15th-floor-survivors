import { GitBranch, LockKeyhole, Plus, Search } from "lucide-react";
import { useMemo, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import type { BranchLease } from "@/lib/contracts";
import type { T3BranchRef } from "@/lib/t3-vcs";

export type BranchChoice = T3BranchRef & {
  protected?: boolean;
  sha?: string;
};

export function BranchPicker({
  open,
  onOpenChange,
  branches,
  leases,
  currentLease,
  currentMemberId,
  suggestedBranch,
  busy,
  onChoose,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  branches: BranchChoice[];
  leases: BranchLease[];
  currentLease?: BranchLease | null;
  currentMemberId: string;
  suggestedBranch: string;
  busy?: boolean;
  onChoose: (branch: string, source: BranchChoice | null) => void;
}) {
  const [query, setQuery] = useState("");
  const normalizedQuery = query.trim().toLocaleLowerCase();
  const filtered = useMemo(
    () =>
      branches.filter(
        (branch) =>
          !normalizedQuery ||
          branch.name.toLocaleLowerCase().includes(normalizedQuery),
      ),
    [branches, normalizedQuery],
  );
  const requested = query.trim() || suggestedBranch;
  const exact = branches.some(
    (branch) =>
      branch.name.toLocaleLowerCase() === requested.toLocaleLowerCase(),
  );

  function reason(branch: BranchChoice) {
    if (branch.isDefault || branch.protected) return "Protected";
    const lease = leases.find(
      (item) =>
        item.branch.toLocaleLowerCase() === branch.name.toLocaleLowerCase() &&
        !["merged", "abandoned"].includes(item.status) &&
        item.id !== currentLease?.id,
    );
    if (lease) {
      return lease.owner.id === currentMemberId
        ? "Used by your other work"
        : `In use by ${lease.owner.name}`;
    }
    return "";
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="branch-picker-dialog">
        <DialogHeader>
          <DialogTitle>Choose branch</DialogTitle>
          <DialogDescription>
            Select an unclaimed branch or create an isolated branch from the
            approved base.
          </DialogDescription>
        </DialogHeader>
        <div className="branch-search">
          <Search size={15} aria-hidden="true" />
          <Input
            autoFocus
            aria-label="Search or create branch"
            value={query}
            placeholder={suggestedBranch}
            onChange={(event) => setQuery(event.target.value)}
          />
        </div>
        <div className="branch-options" role="listbox" aria-label="Branches">
          {filtered.map((branch) => {
            const disabledReason = reason(branch);
            return (
              <Button
                key={`${branch.isRemote ? "remote" : "local"}-${branch.name}`}
                type="button"
                variant="ghost"
                role="option"
                aria-selected={currentLease?.branch === branch.name}
                disabled={busy || Boolean(disabledReason)}
                onClick={() => onChoose(branch.name, branch)}
              >
                <GitBranch size={15} />
                <span>
                  <strong>{branch.name}</strong>
                  <small>
                    {branch.isRemote ? "Remote" : "Local"}
                    {branch.checkedOut ? " · checked out" : ""}
                  </small>
                </span>
                {disabledReason ? (
                  <Badge variant="outline" className="status-unknown">
                    <LockKeyhole size={12} /> {disabledReason}
                  </Badge>
                ) : branch.current ? (
                  <Badge variant="outline" className="status-joined">
                    Current
                  </Badge>
                ) : null}
              </Button>
            );
          })}
          {filtered.length === 0 && (
            <p className="branch-empty">No branches match this search.</p>
          )}
        </div>
        <DialogFooter>
          {!exact && requested && (
            <Button disabled={busy} onClick={() => onChoose(requested, null)}>
              <Plus size={14} /> Create {requested}
            </Button>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
