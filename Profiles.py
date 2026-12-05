"""Personal profile selector. Imports only the adjacent personal manager."""
import os
import sys
import queue
import threading
import tkinter as tk
from tkinter import ttk, messagebox
from manager import Manager

STEAM_LAUNCH = 'steam://rungameid/582010'

def describe(info):
    """One line per package: name and staged version. (Manifests' runtimeValidated
    flag is never set by the builds, so it says nothing and is not shown.)"""
    lines = []
    for item in info:
        text = item['package']
        if 'version' in item:
            text += ' ' + item['version']
        if 'error' in item:
            text += ' (' + item['error'] + ')'
        lines.append(text)
    return '\n'.join(lines) if lines else 'No mods: the unmodded game.'

def main(check=False):
    manager=Manager()
    root=tk.Tk()
    if check: root.withdraw()
    root.title('Monster Hunter Mod Profiles')
    root.geometry('520x330'); root.minsize(520,330)
    frame=ttk.Frame(root,padding=18);frame.pack(fill='both',expand=True)
    ttk.Label(frame,text='Monster Hunter Mod Profiles',font=('Segoe UI',16,'bold')).pack(anchor='w')
    status=tk.StringVar(); details=tk.StringVar()
    selection=tk.StringVar(value=manager.status()['profile'])
    box=ttk.Combobox(frame,state='readonly',textvariable=selection,values=list(manager.registry['profiles']))
    box.pack(fill='x',pady=(14,4))
    ttk.Label(frame,textvariable=details,wraplength=480,foreground='#555').pack(anchor='w')
    ttk.Separator(frame).pack(fill='x',pady=10)
    ttk.Label(frame,textvariable=status,wraplength=480).pack(anchor='w')
    def show_details(*_):
        try: details.set(describe(manager.profile_info(selection.get())))
        except Exception as error: details.set('Cannot read this profile: '+str(error))
    selection.trace_add('write',show_details)
    def display(state):
        versions=', '.join(f'{name} {version}' for name,version in state.get('versions',{}).items())
        status.set(f"Installed: {state['profile']}" + (f" ({versions})" if versions else '') +
            f". Game {'running' if state['gameRunning'] else 'closed'}. " +
            (f"Changed/missing files: {len(state['integrityIssues'])}." if state['integrityIssues'] else 'Files verified.'))
    results=queue.Queue()
    busy=False
    def controls(enabled):
        for button in (apply_button,refresh_button,launch_button): button.config(state='normal' if enabled else 'disabled')
        box.config(state='readonly' if enabled else 'disabled')
    def run(action,message,then=None):
        nonlocal busy
        if busy: return
        busy=True
        status.set(message)
        controls(False)
        def worker():
            try: results.put((action(),None))
            except Exception as error: results.put((None,str(error)))
        threading.Thread(target=worker,daemon=True).start()
        root.after(50,lambda:poll(then))
    def poll(then):
        nonlocal busy
        try: state,error=results.get_nowait()
        except queue.Empty:
            root.after(50,lambda:poll(then));return
        busy=False
        controls(True)
        if error:
            status.set('Switch/check failed. See error details.')
            messagebox.showerror('Mod Profiles',error)
        else:
            display(state)
            if then: then(state)
    def refresh():
        run(manager.status,'Checking files…')
    def apply():
        profile=selection.get()
        run(lambda:manager.switch(profile),f'Switching to {profile}…')
    def launch():
        def start(state):
            if state['gameRunning']:
                messagebox.showinfo('Mod Profiles','The game is already running.');return
            if state['profile']!=selection.get() and not messagebox.askyesno('Mod Profiles',
                    f"{state['profile']} is installed, not {selection.get()}. Launch anyway?"):
                return
            os.startfile(STEAM_LAUNCH)
            status.set(status.get()+' Launching through Steam…')
        run(manager.status,'Checking files…',start)
    buttons=ttk.Frame(frame);buttons.pack(fill='x',side='bottom')
    apply_button=ttk.Button(buttons,text='Apply profile',command=apply);apply_button.pack(side='left')
    launch_button=ttk.Button(buttons,text='Launch game',command=launch);launch_button.pack(side='left',padx=8)
    refresh_button=ttk.Button(buttons,text='Refresh',command=refresh);refresh_button.pack(side='right')
    show_details()
    display(manager.status())
    # Let an in-flight transaction finish rather than terminating its worker.
    root.protocol('WM_DELETE_WINDOW',lambda:status.set('Finishing the current operation…') if busy else root.destroy())
    if check:
        root.update_idletasks();assert len(box['values'])>=3 and details.get();root.destroy()
        print('Personal profile selector controls verified, hidden.')
    else:
        root.mainloop()

if __name__=='__main__':main('--check' in sys.argv)
