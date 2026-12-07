import { useEffect, useRef, useState } from "react";
import { UserAvatar } from "./UserAvatar";

type Props = {
    name: string;
    avatarUrl?: string | null;
    size?: number;
    showName?: boolean;
    onProfile: () => void;
    onMine: () => void;
    onSurvey: () => void;
    onLogout: () => void;
};

export function AccountMenu({
    name, avatarUrl, size = 44, showName = true,
    onProfile, onMine, onSurvey, onLogout,
}: Props) {
    const [open, setOpen] = useState(false);
    const ref = useRef<HTMLDivElement>(null);

    useEffect(() => {
        if (!open) return;
        const onDown = (e: MouseEvent) => {
            if (!ref.current?.contains(e.target as Node)) setOpen(false);
        };
        const onKey = (e: KeyboardEvent) => {
            if (e.key === "Escape") setOpen(false);
        };
        document.addEventListener("mousedown", onDown);
        document.addEventListener("keydown", onKey);
        return () => {
            document.removeEventListener("mousedown", onDown);
            document.removeEventListener("keydown", onKey);
        };
    }, [open]);

    const pick = (fn: () => void) => () => { setOpen(false); fn(); };

    return (
        <div className="hx-account" ref={ref}>
            <button
                type="button"
                className="hx-account-btn"
                aria-haspopup="menu"
                aria-expanded={open}
                onClick={() => setOpen((v) => !v)}
            >
                {showName && <span className="hx-user">{name}</span>}
                <UserAvatar name={name} url={avatarUrl} size={size} />
            </button>
            {open && (
                <ul className="hx-dropdown" role="menu">
                    <li role="none"><button type="button" role="menuitem" onClick={pick(onProfile)}>Trang cá nhân</button></li>
                    <li role="none"><button type="button" role="menuitem" onClick={pick(onMine)}>Của tôi</button></li>
                    <li role="none"><button type="button" role="menuitem" onClick={pick(onSurvey)}>Khảo sát</button></li>
                    <li role="none"><button type="button" role="menuitem" className="danger" onClick={pick(onLogout)}>Đăng xuất</button></li>
                </ul>
            )}
        </div>
    );
}