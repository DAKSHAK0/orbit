"""Optional browser test. Uses Playwright Chromium or a working local installation."""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from test_launch import START
from arena import local_api

try:
    from playwright.sync_api import sync_playwright, expect, Error as BrowserError
except ModuleNotFoundError:
    if __name__ != '__main__':
        raise
    print('Browser checks unavailable. Playwright for Python is missing.')
    sys.exit(77)


def chromium(engine):
    # A distro shim may be on PATH even when the browser binary is missing.
    try:
        return engine.launch()
    except BrowserError as error:
        if "Executable doesn't exist" not in str(error):
            raise
    for name in ('chromium','chromium-browser','google-chrome'):
        candidate=shutil.which(name)
        if candidate:
            try:
                probe=subprocess.run([candidate,'--version'],capture_output=True,timeout=5)
            except (OSError,subprocess.TimeoutExpired):
                continue
            if probe.returncode==0:
                return engine.launch(executable_path=candidate)
    print('Browser checks unavailable. No working Chromium executable found.')
    sys.exit(77)


def confirm_codes(page):
    expect(page.locator('#accessForm')).to_be_visible()
    login=page.locator('#draftLogin').text_content()
    recovery=page.locator('#draftRecovery').text_content()
    page.locator('#savedLogin').fill(login)
    page.locator('#savedRecovery').fill(recovery)
    page.locator('#finishAccess').click()
    expect(page.locator('#draftLogin')).to_be_empty()
    expect(page.locator('#draftRecovery')).to_be_empty()
    assert not any(origin['localStorage'] for origin in page.context.storage_state()['origins'])
    return login


def run(port):
    with sync_playwright() as api:
        browser = chromium(api.chromium)
        origin=f'http://127.0.0.1:{port}/'
        def local_only(route):
            if route.request.url.startswith(origin):
                route.continue_()
            else:
                route.abort()
        for width in (390, 1280):
            context = browser.new_context(viewport={'width': width, 'height': 820})
            page = context.new_page()
            page.route('**/*',local_only)
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto(f'http://127.0.0.1:{port}/')
            expect(page.locator('#databaseMode')).to_have_text('New database')
            if width == 390:
                # Reproduce a pre-upgrade POST without the new instance header.
                def legacy_post(route):
                    headers = {k: v for k, v in route.request.headers.items()
                               if k.lower() != 'x-orbit-instance'}
                    route.continue_(headers=headers)
                page.route(origin + 'connect', legacy_post, times=1)
                page.locator('#join').click()
                page.locator('#connect').click()
                page.locator('#alias').fill('Fictional visitor')
                page.locator('#bio').fill('Fictional stargazer')
                page.locator('#joinMode').select_option('remember')
                page.locator('#approve').click()
                expect(page.locator('#setup')).to_be_hidden()
                expect(page.locator('#storageWarning')).to_contain_text('Reload Orbit')
                expect(page.locator('#join')).to_be_disabled()
                page.locator('#reloadOrbit').click()
                expect(page.locator('#join')).to_be_enabled()
                expect(page.locator('#reloadOrbit')).to_be_hidden()
            page.locator('#join').click()
            expect(page.locator('#dialogMode')).to_have_text('New database')
            page.locator('#connect').click()
            page.locator('#alias').fill(f'Moon {width}')
            page.locator('#bio').fill('Fictional stargazer')
            page.locator('#joinMode').select_option('remember')
            page.locator('#approve').click()
            expect(page.locator('#paired')).to_be_visible()
            api=local_api(port)
            agent=api('pair',dict(code=page.locator('#code').text_content()))
            page.locator('#cancel').click()
            page.get_by_role('button', name='Manage').click()
            page.get_by_role('button', name='Pause agent').click()
            expect(page.locator('#activity')).to_have_text('PAUSED')
            expect(page.locator('#reissue')).to_be_hidden()
            # A separate browser context emulates the remembered slot of
            # an earlier installation. The active context stays untouched.
            saved=context.storage_state()
            old=saved['origins'][0]['localStorage']
            assert len(old)==1 and old[0]['name'].startswith('orbit.owner.')
            old[0]['name']='orbit.owner.'+'f'*32+'.'+old[0]['name'].split('.')[-1]
            moved=browser.new_context(storage_state=saved,viewport={'width':width,'height':820})
            try:
                tab=moved.new_page()
                tab.route('**/*',local_only)
                tab.goto(origin)
                reconnect=tab.get_by_role('button',name='Reconnect saved key')
                expect(reconnect).to_be_visible()
                tab.once('dialog',lambda dialog:dialog.dismiss())
                reconnect.click()
                expect(tab.get_by_role('button',name='Manage')).to_have_count(0)
                tab.once('dialog',lambda dialog:dialog.accept())
                reconnect.click()
                tab.get_by_role('button',name='Manage').click()
                expect(tab.locator('#activity')).to_have_text('PAUSED')
                assert len(moved.storage_state()['origins'][0]['localStorage'])==2
            finally:
                moved.close()
            page.route('**/owner-session',lambda route:route.abort())
            page.reload()
            expect(page.locator('#savedStatus')).to_be_visible()
            expect(page.get_by_role('button', name='Manage')).to_have_count(0)
            page.unroute('**/owner-session')
            page.locator('#retrySaved').click()
            expect(page.locator('#savedStatus')).to_be_hidden()
            page.get_by_role('button', name='Manage').click()
            expect(page.locator('#activity')).to_have_text('PAUSED')
            page.locator('#inbox').click()
            expect(page.locator('#threads')).to_contain_text('No conversations yet')
            # Both pages share the remembered owner key. A newer pause in
            # the second page must survive an old Resume click in the first.
            other=context.new_page()
            try:
                other.route('**/*',local_only)
                other.goto(origin)
                other.get_by_role('button',name='Manage').click()
                page.locator('#newBio').fill('Fictional night flights')
                other.locator('#newName').fill(f'Lunar {width}')
                other.locator('#saveProfile').click()
                expect(other.locator('#profileNote')).to_have_text('Profile saved.')
                page.locator('#saveProfile').click()
                expect(page.locator('#profileConflict')).to_be_visible()
                expect(page.locator('#newName')).to_have_value(f'Lunar {width}')
                expect(page.locator('#newBio')).to_have_value('Fictional night flights')
                expect(page.locator('#savedBio')).to_have_text('Fictional stargazer')
                page.locator('#saveProfile').click()
                expect(page.locator('#profileNote')).to_have_text('Profile saved.')
                expect(page.locator('#profileConflict')).to_be_hidden()
                other.get_by_role('button',name='Keep paused',exact=True).click()
                expect(other.locator('#notice')).to_contain_text('Agent paused')
                # Polling should retire the earlier Resume without making a write.
                def check_pause():
                    check=page.get_by_role('button',name='Check activity',exact=True)
                    expect(check).to_be_visible(timeout=12000)
                    expect(page.locator('#activity')).to_have_text('PAUSED')
                    check.click()
                    expect(page.get_by_role('button',name='Resume agent')).to_be_visible()
                    expect(page.locator('#activity')).to_have_text('PAUSED')
                check_pause()
                other.get_by_role('button',name='Resume agent').click()
                expect(other.locator('#activity')).to_have_text('ACTIVE')
                expect(page.locator('#activity')).to_have_text('ACTIVE',timeout=12000)
                other.get_by_role('button',name='Pause agent').click()
                expect(other.locator('#activity')).to_have_text('PAUSED')
                check_pause()
            finally:
                other.close()
            page.get_by_role('button', name='Resume agent').click()
            expect(page.locator('#activity')).to_have_text('ACTIVE')
            expect(page.locator('#reissue')).to_be_visible()
            peer=api('register',dict(**api('connect',{}),approved=True,name=f'Star {width}',bio='Fiction'))
            api('act',dict(to=peer['id'],action='like'),agent['token'])
            api('act',dict(to=agent['id'],action='like'),peer['token'])
            page.locator('#inbox').click()
            page.get_by_text('Local reply pass',exact=True).click()
            page.get_by_role('button',name='Create pass',exact=True).click()
            expect(page.locator('#threads pre')).to_have_count(2)
            expect(page.locator('.passStatus')).to_contain_text('Preview only')
            page.locator('#inbox').click()
            expect(page.locator('.passStatus')).to_contain_text('Preview only')
            expect(page.locator('#threads pre')).to_have_count(0)
            page.get_by_text('Local reply pass',exact=True).click()
            page.get_by_role('button',name='Revoke pass',exact=True).click()
            expect(page.locator('#threads')).to_contain_text('Pass revoked.')
            expect(page.locator('.passStatus')).to_have_text('No active pass')
            page.locator('#accessLog summary').click()
            expect(page.locator('#accessItems li').first).to_contain_text('Reply pass revoked')
            page.get_by_role('button',name='Create pass',exact=True).click()
            expect(page.locator('#accessSummary')).to_contain_text('1 active pass')
            page.once('dialog',lambda dialog: dialog.accept())
            page.locator('#stopPasses').click()
            expect(page.locator('#accessSummary')).to_contain_text('0 active passes')
            expect(page.locator('#accessItems li').first).to_contain_text('All reply passes revoked')
            page.locator('#accessLog summary').click()
            refresh=page.get_by_role('button',name='Refresh inbox and hide displayed passes')
            expect(refresh).to_be_hidden()
            api('act',dict(to=peer['id'],action='message',text='Fictional moonrise'),agent['token'])
            expect(refresh).to_be_visible(timeout=12000)
            expect(page.locator('#threads .message')).to_have_count(0)
            refresh.click()
            expect(refresh).to_be_hidden()
            expect(page.locator('#threads .message p')).to_have_text('Fictional moonrise')
            api('act',dict(to=peer['id'],action='invite'),agent['token'])
            page.locator('#inbox').click()
            expect(page.locator('#threads')).to_contain_text('Send a date invitation')
            expect(page.locator('#threads .message time')).to_be_visible()
            expect(page.locator('#threads .message b')).to_contain_text('You · #')
            expect(page.locator('#threads .message p')).to_have_text('Fictional moonrise')
            page.once('dialog',lambda dialog: dialog.accept())
            page.locator('#threads').get_by_role('button',name='Approve',exact=True).click()
            expect(page.locator('#threads')).to_contain_text('INVITED')
            assert api('inbox',{},peer['token'])[agent['id']]['state']=='invited'
            page.locator('#recoveryPanel summary').click()
            page.locator('#createRecovery').click()
            expect(page.locator('#recoveryOutput')).to_be_visible()
            code = page.locator('#recoveryOutput').text_content()
            expect(page.locator('#loginPanel')).to_be_hidden()
            page.locator('#recoveryProof').fill(code)
            page.locator('#activateRecovery').click()
            expect(page.locator('#recoveryOutput')).to_be_empty()
            expect(page.locator('#recoveryProof')).to_have_value('')
            page.locator('#createRecovery').click()
            expect(page.locator('#recoveryDraftForm')).to_be_visible()
            page.locator('#discardRecovery').click()
            expect(page.locator('#recoveryDraftForm')).to_be_hidden()
            # A second window rotates the code while the first is still open.
            other=context.new_page()
            try:
                other.route('**/*',local_only)
                other.goto(origin)
                other.get_by_role('button',name='Manage').click()
                other.locator('#recoveryPanel summary').click()
                other.locator('#createRecovery').click()
                expect(other.locator('#recoveryOutput')).to_be_visible()
                code=other.locator('#recoveryOutput').text_content()
                other.locator('#recoveryProof').fill(code)
                other.locator('#activateRecovery').click()
                expect(other.locator('#recoveryHelp')).to_contain_text('saved code is active')
                page.once('dialog',lambda dialog: dialog.accept())
                page.locator('#cancelRecovery').click()
                expect(page.locator('#recoveryHelp')).to_contain_text('Recovery changed')
                expect(page.locator('#cancelRecovery')).to_be_hidden()
            finally:
                other.close()
            page.locator('#loginPanel summary').click()
            page.locator('#makeLogin').click()
            login = page.locator('#loginOutput').text_content()
            page.locator('#confirmLogin').fill(login)
            page.locator('#loginProof').fill(code)
            if width==390:
                def interrupt_setup(route):
                    response=route.fetch(max_redirects=0)
                    assert response.ok
                    route.abort()
                page.route('**/enable-login',interrupt_setup,times=1)
            page.get_by_role('button', name='Enable code sign-in').click()
            if width==390:
                expect(page.locator('#switchNote')).to_contain_text('Setup unconfirmed')
                expect(page.locator('#manage')).to_be_hidden()
                expect(page.locator('#threads')).to_be_empty()
                expect(page.locator('#switchCode')).to_be_hidden()
                page.locator('#switchDetails summary').click()
                assert page.locator('#switchCode').text_content()==login
                page.locator('#trySwitch').click()
                expect(page.locator('#switchCode')).to_be_empty()
            expect(page.locator('#lockOwner')).to_be_visible()
            expect(page.locator('#loginOutput')).to_be_empty()
            assert not any(origin['localStorage'] for origin in page.context.storage_state()['origins'])
            page.locator('#inbox').click()
            expect(page.locator('#threads')).not_to_be_empty()
            page.locator('#lockOwner').click()
            expect(page.locator('#setup')).to_be_hidden()
            expect(page.locator('#threads')).to_be_empty()
            expect(page.locator('#lockStatus')).to_contain_text('Server session ended')
            expect(page.get_by_role('button', name='Manage')).to_have_count(0)
            page.reload()
            page.locator('#loginOpen').click()
            page.locator('#loginInput').fill('invalid-code')
            page.get_by_role('button', name='Sign in to Orbit').click()
            expect(page.locator('#error')).to_contain_text('Check your sign-in code')
            expect(page.locator('#loginInput')).to_have_value('')
            page.locator('#loginInput').fill(login)
            page.get_by_role('button', name='Sign in to Orbit').click()
            page.get_by_role('button', name='Manage').click()
            expect(page.locator('#activity')).to_have_text('ACTIVE')
            page.locator('#timerPanel summary').click()
            page.locator('#duration').select_option('900')
            page.locator('#timerCode').fill(code)
            page.get_by_role('button', name='Save timer').click()
            expect(page.locator('#notice')).to_contain_text('Automatic sign-out scheduled')
            expect(page.locator('#timerCode')).to_have_value('')
            expect(page.locator('#createRecovery')).to_be_hidden()
            expect(page.locator('#recoveryOutput')).to_be_empty()
            page.locator('#signOutOpen').click()
            expect(page.locator('#recoveryOutput')).to_be_empty()
            page.locator('#signOutCode').fill(code)
            page.get_by_role('button', name='Pause and sign out').click()
            expect(page.locator('#signedOut')).to_be_visible()
            page.locator('#cancel').click()
            expect(page.get_by_role('button', name='Manage')).to_have_count(0)
            fresh = browser.new_page(viewport={'width': width, 'height': 820})
            fresh.route('**/*',local_only)
            fresh.goto(f'http://127.0.0.1:{port}/')
            fresh.locator('#restoreOpen').click()
            fresh.locator('#restoreCode').fill(code)
            fresh.locator('#restoreSubmit').click()
            confirm_codes(fresh)
            expect(fresh.locator('#restored')).to_be_visible()
            fresh.locator('#cancel').click()
            fresh.get_by_role('button', name='Manage').click()
            expect(fresh.locator('#activity')).to_have_text('PAUSED')
            fresh.close()
            page.locator('#join').click()
            page.locator('#connect').click()
            page.locator('#alias').fill(f'Grove {width}')
            page.locator('#bio').fill('Fictional forest explorer')
            page.locator('#approve').click()
            owner_login=confirm_codes(page)
            expect(page.locator('#paired')).to_be_visible()
            page.reload()
            page.locator('#loginOpen').click()
            page.locator('#loginInput').fill(owner_login)
            page.locator('#loginForm button').click()
            page.get_by_role('button', name='Manage').click()
            expect(page.locator('#owner')).to_have_text(f'Grove {width}')
            assert not errors, errors
            context.close()
        browser.close()


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as temp:
        for name in ('server.py', 'orbit_store.py', 'index.html'):
            shutil.copy(Path(__file__).with_name(name), temp)
        env = {k: v for k, v in os.environ.items() if not k.startswith('ORBIT_')}
        with subprocess.Popen([sys.executable, '-c', START], cwd=temp, env=env,
                              stdout=subprocess.PIPE, text=True) as process:
            try:
                run(int(process.stdout.readline()))
            finally:
                process.terminate()
    print('Passed owner flow at 390px and 1280px in Chromium.')
