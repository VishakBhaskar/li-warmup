import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { WebSocketProvider } from "@/hooks/useWebSocket";
import { useQuery } from "@tanstack/react-query";
import {
  Flame,
  LayoutDashboard,
  Users,
  History,
  Bell,
  Settings,
  UserCog,
  LogOut,
} from "lucide-react";
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupContent,
  SidebarHeader,
  SidebarMenu,
  SidebarMenuBadge,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarProvider,
  SidebarInset,
  SidebarTrigger,
  SidebarSeparator,
} from "@/components/ui/sidebar";
import { Separator } from "@/components/ui/separator";
import { Button } from "@/components/ui/button";
import { RuntimeModeBadges } from "@/components/RuntimeModeBadges";
import { getNotifications } from "@/lib/api";
import { useWorkerStatus } from "@/hooks/useWorkerStatus";
import { useAuth } from "@/contexts/AuthContext";

function AppSidebar() {
  const navigate = useNavigate();
  const { data: notifications } = useQuery({
    queryKey: ["notifications"],
    queryFn: getNotifications,
    refetchInterval: 30_000,
  });

  const workerStatus = useWorkerStatus();
  const { user, logout, hasRole } = useAuth();
  const unreadCount = notifications?.filter((n) => !n.read).length ?? 0;

  const navItems = [
    { title: "Dashboard", path: "/", icon: LayoutDashboard },
    { title: "Accounts", path: "/accounts", icon: Users },
    { title: "Job History", path: "/jobs", icon: History },
    { title: "Notifications", path: "/notifications", icon: Bell },
    ...(hasRole("admin") ? [{ title: "Settings", path: "/settings", icon: Settings }] : []),
    ...(hasRole("admin") ? [{ title: "Users", path: "/users", icon: UserCog }] : []),
  ];

  return (
    <Sidebar>
      <SidebarHeader className="px-4 py-4">
        <div className="flex items-center gap-2">
          <Flame className="size-5 text-orange-500" />
          <h2 className="text-lg font-semibold tracking-tight">
            LinkedIn Warmup
          </h2>
        </div>
      </SidebarHeader>
      <SidebarContent>
        <SidebarGroup>
          <SidebarGroupContent>
            <SidebarMenu>
              {navItems.map((item) => (
                <SidebarMenuItem key={item.title}>
                  <SidebarMenuButton
                    render={
                      <NavLink to={item.path} end={item.path === "/"} />
                    }
                  >
                    <item.icon className="size-4" />
                    <span>{item.title}</span>
                  </SidebarMenuButton>
                  {item.title === "Notifications" && unreadCount > 0 && (
                    <SidebarMenuBadge className="bg-destructive text-white text-[10px] rounded-full min-w-[18px] h-[18px] flex items-center justify-center">
                      {unreadCount}
                    </SidebarMenuBadge>
                  )}
                </SidebarMenuItem>
              ))}
            </SidebarMenu>
          </SidebarGroupContent>
        </SidebarGroup>
      </SidebarContent>
      <SidebarFooter className="px-3 py-3 space-y-2">
        <div className="flex items-center gap-2 text-sm text-muted-foreground">
          <span className="relative flex size-2">
            <span
              className={`absolute inline-flex size-full rounded-full opacity-75 ${
                workerStatus.online ? "bg-green-400 animate-ping" : "bg-red-400"
              }`}
            />
            <span
              className={`relative inline-flex size-2 rounded-full ${
                workerStatus.online ? "bg-green-500" : "bg-red-500"
              }`}
            />
          </span>
          <span>
            {workerStatus.online ? "Worker Online" : "Worker Offline"}
          </span>
        </div>
        <RuntimeModeBadges workerStatus={workerStatus} />
        {user && (
          <>
            <SidebarSeparator />
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2 min-w-0">
                <div className="flex size-7 shrink-0 items-center justify-center rounded-full bg-primary text-primary-foreground text-xs font-medium">
                  {user.name.charAt(0).toUpperCase()}
                </div>
                <div className="min-w-0">
                  <p className="text-sm font-medium truncate">{user.name}</p>
                  <p className="text-[10px] text-muted-foreground">{user.role}</p>
                </div>
              </div>
              <Button
                variant="ghost"
                size="icon-sm"
                onClick={() => {
                  logout();
                  navigate("/login");
                }}
                title="Sign out"
              >
                <LogOut className="size-4" />
              </Button>
            </div>
          </>
        )}
      </SidebarFooter>
    </Sidebar>
  );
}

export default function Layout() {
  return (
    <WebSocketProvider>
      <SidebarProvider>
        <AppSidebar />
        <SidebarInset>
          <header className="flex h-14 shrink-0 items-center gap-2 border-b px-4">
            <SidebarTrigger className="-ml-1" />
            <Separator orientation="vertical" className="mr-2 h-4" />
          </header>
          <main className="flex-1 overflow-auto">
            <Outlet />
          </main>
        </SidebarInset>
      </SidebarProvider>
    </WebSocketProvider>
  );
}
