import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Plus, Pencil, Trash2, Shield } from "lucide-react";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table, TableBody, TableCell, TableHead, TableHeader, TableRow,
} from "@/components/ui/table";
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter, DialogDescription,
} from "@/components/ui/dialog";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import { getUsers, createUser, updateUser, deleteUser } from "@/lib/api";
import { useAuth } from "@/contexts/AuthContext";
import type { AuthUser } from "@/types";

const roleBadge: Record<string, "default" | "secondary" | "outline"> = {
  admin: "default",
  manager: "secondary",
  viewer: "outline",
};

function relTime(iso: string | null) {
  if (!iso) return "Never";
  const d = new Date(iso);
  return d.toLocaleDateString([], { month: "short", day: "numeric" }) +
    " " + d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

export default function UsersPage() {
  const queryClient = useQueryClient();
  const { user: me } = useAuth();
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<AuthUser | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<AuthUser | null>(null);

  const [form, setForm] = useState({ name: "", email: "", password: "", confirmPassword: "", role: "viewer" });

  const { data: users, isLoading } = useQuery({ queryKey: ["users"], queryFn: getUsers });

  const createMut = useMutation({
    mutationFn: (d: Parameters<typeof createUser>[0]) => createUser(d),
    onSuccess: () => { toast.success("User created"); queryClient.invalidateQueries({ queryKey: ["users"] }); closeModal(); },
    onError: (e: Error) => toast.error(e.message),
  });
  const updateMut = useMutation({
    mutationFn: ({ id, data }: { id: string; data: Parameters<typeof updateUser>[1] }) => updateUser(id, data),
    onSuccess: () => { toast.success("User updated"); queryClient.invalidateQueries({ queryKey: ["users"] }); closeModal(); },
    onError: (e: Error) => toast.error(e.message),
  });
  const deleteMut = useMutation({
    mutationFn: deleteUser,
    onSuccess: () => { toast.success("User deleted"); queryClient.invalidateQueries({ queryKey: ["users"] }); setDeleteTarget(null); },
    onError: (e: Error) => toast.error(e.message),
  });

  function openCreate() {
    setEditing(null);
    setForm({ name: "", email: "", password: "", confirmPassword: "", role: "viewer" });
    setModalOpen(true);
  }
  function openEdit(u: AuthUser) {
    setEditing(u);
    setForm({ name: u.name, email: u.email, password: "", confirmPassword: "", role: u.role });
    setModalOpen(true);
  }
  function closeModal() { setModalOpen(false); setEditing(null); }

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!editing && form.password.length < 8) { toast.error("Password must be at least 8 characters"); return; }
    if (!editing && form.password !== form.confirmPassword) { toast.error("Passwords do not match"); return; }
    if (editing) {
      const data: Parameters<typeof updateUser>[1] = { name: form.name, email: form.email, role: form.role };
      if (form.password) {
        if (form.password.length < 8) { toast.error("Password must be at least 8 characters"); return; }
        if (form.password !== form.confirmPassword) { toast.error("Passwords do not match"); return; }
        data.password = form.password;
      }
      updateMut.mutate({ id: editing.id, data });
    } else {
      createMut.mutate({ name: form.name, email: form.email, password: form.password, role: form.role });
    }
  }

  const isMasterAdmin = (u: AuthUser) => u.role === "admin" && u.id === (users ?? []).find(x => x.role === "admin")?.id;

  return (
    <div className="p-6 space-y-4">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold">Users</h1>
        <Button onClick={openCreate}><Plus className="size-4 mr-1" />Add User</Button>
      </div>

      <Card>
        <CardContent className="p-0">
          {isLoading ? (
            <div className="p-4 space-y-3">{[1,2,3].map(i => <Skeleton key={i} className="h-12 w-full" />)}</div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Name</TableHead>
                  <TableHead>Email</TableHead>
                  <TableHead>Role</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Last Login</TableHead>
                  <TableHead className="text-right">Actions</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {(users ?? []).map((u) => (
                  <TableRow key={u.id}>
                    <TableCell className="font-medium">
                      {u.name}
                      {isMasterAdmin(u) && <Shield className="inline size-3.5 ml-1.5 text-purple-500" />}
                    </TableCell>
                    <TableCell>{u.email}</TableCell>
                    <TableCell><Badge variant={roleBadge[u.role] ?? "outline"}>{u.role}</Badge></TableCell>
                    <TableCell>
                      <Badge variant={u.is_active ? "default" : "destructive"}>
                        {u.is_active ? "Active" : "Inactive"}
                      </Badge>
                    </TableCell>
                    <TableCell className="text-xs">{relTime(u.last_login_at)}</TableCell>
                    <TableCell className="text-right">
                      <div className="flex justify-end gap-1">
                        <Button variant="ghost" size="icon-sm" onClick={() => openEdit(u)}
                          disabled={isMasterAdmin(u) && u.id !== me?.id}>
                          <Pencil className="size-3.5" />
                        </Button>
                        <Button variant="ghost" size="icon-sm" onClick={() => setDeleteTarget(u)}
                          disabled={isMasterAdmin(u) || u.id === me?.id}>
                          <Trash2 className="size-3.5 text-destructive" />
                        </Button>
                      </div>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      {/* Create / Edit modal */}
      <Dialog open={modalOpen} onOpenChange={setModalOpen}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>{editing ? "Edit User" : "Add User"}</DialogTitle>
            <DialogDescription>{editing ? "Update user details." : "Create a new user account."}</DialogDescription>
          </DialogHeader>
          <form onSubmit={handleSubmit} className="space-y-4">
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-1.5">
                <label className="text-sm font-medium">Name</label>
                <Input required value={form.name} onChange={e => setForm(f => ({ ...f, name: e.target.value }))} />
              </div>
              <div className="space-y-1.5">
                <label className="text-sm font-medium">Email</label>
                <Input type="email" required value={form.email} onChange={e => setForm(f => ({ ...f, email: e.target.value }))} />
              </div>
              <div className="space-y-1.5">
                <label className="text-sm font-medium">Password{editing ? " (leave blank to keep)" : ""}</label>
                <Input type="password" value={form.password} required={!editing}
                  onChange={e => setForm(f => ({ ...f, password: e.target.value }))} placeholder={editing ? "Unchanged" : "Min 8 chars"} />
              </div>
              <div className="space-y-1.5">
                <label className="text-sm font-medium">Confirm Password</label>
                <Input type="password" value={form.confirmPassword} required={!editing || !!form.password}
                  onChange={e => setForm(f => ({ ...f, confirmPassword: e.target.value }))} />
              </div>
            </div>
            <div className="space-y-1.5">
              <label className="text-sm font-medium">Role</label>
              <Select value={form.role} onValueChange={value => setForm(f => ({ ...f, role: value ?? f.role }))}>
                <SelectTrigger className="w-full"><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="viewer">Viewer</SelectItem>
                  <SelectItem value="manager">Manager</SelectItem>
                  <SelectItem value="admin">Admin</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <DialogFooter>
              <Button type="submit" disabled={createMut.isPending || updateMut.isPending}>
                {editing ? "Update User" : "Create User"}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {/* Delete confirmation */}
      <Dialog open={!!deleteTarget} onOpenChange={o => !o && setDeleteTarget(null)}>
        <DialogContent className="sm:max-w-sm">
          <DialogHeader>
            <DialogTitle>Delete User</DialogTitle>
            <DialogDescription>Delete "{deleteTarget?.name}"? This cannot be undone.</DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setDeleteTarget(null)}>Cancel</Button>
            <Button variant="destructive" onClick={() => deleteTarget && deleteMut.mutate(deleteTarget.id)}
              disabled={deleteMut.isPending}>{deleteMut.isPending ? "Deleting..." : "Delete"}</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
