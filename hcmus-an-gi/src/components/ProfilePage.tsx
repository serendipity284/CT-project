import { useRef, useState } from "react";
import { ArrowLeft } from "lucide-react";
import { UserAvatar } from "./UserAvatar";
import { avatarSrc, resetAvatarApi, uploadAvatar } from "../lib/api";
import { shrinkImage } from "../lib/image";

type Props = {
    name: string;
    email: string;
    avatarUrl: string | null;
    canEdit: boolean; // chỉ sửa được ảnh khi có backend
    onBack: () => void;
    onAvatarChange: (url: string | null) => void;
    onNameChange: (name: string) => Promise<void>;
};

export function ProfilePage({ name, email, avatarUrl, canEdit, onBack, onAvatarChange, onNameChange }: Props) {
    const fileRef = useRef<HTMLInputElement>(null);
    const [busy, setBusy] = useState(false);
    const [msg, setMsg] = useState("");
    const [editing, setEditing] = useState(false);
    const [draft, setDraft] = useState(name);

    async function saveName() {
        const clean = draft.trim();
        if (!clean) { setMsg("Tên không được để trống."); return; }
        if (clean === name) { setEditing(false); return; }
        setBusy(true);
        setMsg("");
        try {
            await onNameChange(clean);
            setEditing(false);
            setMsg("Đã đổi tên.");
        } catch (e) {
            setMsg(e instanceof Error ? e.message : "Không đổi được tên");
        } finally {
            setBusy(false);
        }
    }

    async function pick(file?: File) {
        if (!file) return;
        setBusy(true);
        setMsg("");
        try {
            const res = await uploadAvatar(await shrinkImage(file, 800));
            onAvatarChange(avatarSrc(res.user.avatar_url));
            setMsg("Đã cập nhật ảnh đại diện.");
        } catch (e) {
            setMsg(e instanceof Error ? e.message : "Lỗi tải ảnh");
        } finally {
            setBusy(false);
        }
    }

    async function reset() {
        setBusy(true);
        setMsg("");
        try {
            await resetAvatarApi();
            onAvatarChange(null);
        } catch (e) {
            setMsg(e instanceof Error ? e.message : "Lỗi");
        } finally {
            setBusy(false);
        }
    }

    return (
        <div className="hx-app">
            <header className="hx-header">
                <h1 className="hx-logo">HCMUS ĂN GÌ</h1>
            </header>
            <div className="hx-page">
                <div className="hx-page-bar">
                    <button type="button" className="hx-back-btn" onClick={onBack}>
                        <ArrowLeft size={18} /> Quay lại
                    </button>
                    <h2 className="hx-page-title">Trang cá nhân</h2>
                    <span style={{ width: "7rem" }} />
                </div>

                <div className="hx-page-body hx-profile">
                    <UserAvatar name={name} url={avatarUrl} size={112} />
                    {editing ? (
                        <div className="hx-profile-actions">
                            <input
                                className="field"
                                style={{ maxWidth: "16rem" }}
                                value={draft}
                                maxLength={120}
                                autoFocus
                                onChange={(e) => setDraft(e.target.value)}
                                onKeyDown={(e) => {
                                    if (e.key === "Enter") void saveName();
                                    if (e.key === "Escape") { setEditing(false); setDraft(name); }
                                }}
                            />
                            <button type="button" className="hx-switch" disabled={busy} onClick={() => void saveName()}>
                                {busy ? "Đang lưu…" : "Lưu"}
                            </button>
                            <button type="button" className="hx-back-btn" disabled={busy}
                                onClick={() => { setEditing(false); setDraft(name); setMsg(""); }}>
                                Hủy
                            </button>
                        </div>
                    ) : (
                        <div className="hx-profile-actions">
                            <h3 className="hx-page-h3" style={{ margin: 0 }}>{name}</h3>
                            <button type="button" className="hx-back-btn"
                                onClick={() => { setDraft(name); setEditing(true); setMsg(""); }}>
                                Đổi tên
                            </button>
                        </div>
                    )}
                    <p className="hx-muted">{email}</p>

                    {canEdit ? (
                        <div className="hx-profile-actions">
                            <input ref={fileRef} type="file" accept="image/*" hidden
                                onChange={(e) => { void pick(e.target.files?.[0]); e.target.value = ""; }} />
                            <button type="button" className="hx-switch" disabled={busy}
                                onClick={() => fileRef.current?.click()}>
                                {busy ? "Đang xử lý…" : "Đổi ảnh đại diện"}
                            </button>
                            {avatarUrl && (
                                <button type="button" className="hx-back-btn" disabled={busy} onClick={() => void reset()}>
                                    Dùng ảnh mặc định
                                </button>
                            )}
                        </div>
                    ) : (
                        <p className="hx-muted">Cần bật backend (VITE_API_URL) để đổi ảnh đại diện.</p>
                    )}
                    {msg && <p className="hx-muted">{msg}</p>}
                </div>
            </div>
        </div>
    );
}