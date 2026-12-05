"""Personal profile selector. Imports only the adjacent personal manager."""
import sys
import queue
import threading
import tkinter as tk
from tkinter import ttk, messagebox
from manager import Manager

def main(check=False):
    manager=Manager()
    root=tk.Tk()
    if check: root.withdraw()
    root.title('Monster Hunter Mod Profiles')
    root.geometry('500x235'); root.minsize(500,235)
    frame=ttk.Frame(root,padding=18);frame.pack(fill='both',expand=True)
    ttk.Label(frame,text='Monster Hunter Mod Profiles',font=('Segoe UI',16,'bold')).pack(anchor='w')
    status=tk.StringVar()
    selection=tk.StringVar(value=manager.status()['profile'])
    box=ttk.Combobox(frame,state='readonly',textvariable=selection,values=list(manager.registry['profiles']))
    box.pack(fill='x',pady=14)
    ttk.Label(frame,textvariable=status,wraplength=460).pack(anchor='w')
    def display(state):
        status.set(f"Active: {state['profile']}. Game {'open' if state['gameRunning'] else 'closed'}. " +
            (f"Changed/missing files: {len(state['integrityIssues'])}." if state['integrityIssues'] else 'Files verified.'))
    results=queue.Queue()
    busy=False
    def run(action,message):
        nonlocal busy
        if busy: return
        busy=True
        status.set(message)
        apply_button.config(state='disabled');refresh_button.config(state='disabled');box.config(state='disabled')
        def worker():
            try: results.put((action(),None))
            except Exception as error: results.put((None,str(error)))
        threading.Thread(target=worker,daemon=True).start()
        root.after(50,poll)
    def poll():
        nonlocal busy
        try: state,error=results.get_nowait()
        except queue.Empty:
            root.after(50,poll);return
        busy=False
        apply_button.config(state='normal');refresh_button.config(state='normal');box.config(state='readonly')
        if error:
            status.set('Switch/check failed. See error details.')
            messagebox.showerror('Mod Profiles',error)
        else: display(state)
    def refresh():
        run(manager.status,'Checking files…')
    def apply():
        profile=selection.get()
        run(lambda:manager.switch(profile),f'Switching to {profile}…')
    buttons=ttk.Frame(frame);buttons.pack(fill='x',pady=14)
    apply_button=ttk.Button(buttons,text='Apply profile',command=apply);apply_button.pack(side='left')
    refresh_button=ttk.Button(buttons,text='Refresh',command=refresh);refresh_button.pack(side='right')
    display(manager.status())
    # Let an in-flight transaction finish rather than terminating its worker.
    root.protocol('WM_DELETE_WINDOW',lambda:status.set('Finishing the current operation…') if busy else root.destroy())
    if check:
        root.update_idletasks();assert len(box['values'])>=3;root.destroy()
        print('Personal profile selector controls verified, hidden.')
    else:
        root.mainloop()

if __name__=='__main__':main('--check' in sys.argv)
