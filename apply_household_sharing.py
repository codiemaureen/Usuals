"""Apply household UI to the current Usuals repo. Run: python apply_household_sharing.py"""
from pathlib import Path
from shutil import copy2

root = Path(__file__).resolve().parent
files = {name: root / name for name in ("index.html", "app.js", "styles.css")}
for name, path in files.items():
    if not path.exists():
        raise SystemExit(f"Missing {name}. Copy this script into the root of your Usuals repository first.")

html = files['index.html'].read_text(encoding='utf-8')
js = files['app.js'].read_text(encoding='utf-8')
css = files['styles.css'].read_text(encoding='utf-8')
if 'householdSharePanel' in html or 'householdSharePanel' in js:
    raise SystemExit('Household sharing appears to be installed already; no changes made.')

needle = '<button class="secondary" id="logout" type="button">Sign out</button>'
assert html.count(needle) == 1, 'Could not locate original Account panel'
html = html.replace(needle, '''<section class="household-panel" id="householdSharePanel">
  <h4>My Household</h4>
  <p>Share one grocery list across separate Usuals accounts.</p>
  <div id="householdMembers" aria-live="polite">Loading household members…</div>
  <div id="householdOwnerActions" hidden>
    <button class="secondary" id="createHouseholdInvite" type="button">＋ Invite household member</button>
    <div id="householdInviteResult" hidden>
      <p>Share this one-time code privately. It expires after 7 days.</p>
      <code id="householdInviteCode"></code>
      <button class="secondary" id="copyHouseholdInvite" type="button">Copy code</button>
    </div>
  </div>
  <form id="householdJoinForm">
    <label>Have an invitation code?<input id="householdJoinCode" required placeholder="Paste invitation code" autocomplete="off"></label>
    <p class="household-warning">Joining another household replaces your current personal grocery list. Back it up first if you want to keep it.</p>
    <button class="secondary" id="joinHousehold" type="submit">Join Household</button>
  </form>
  <p id="householdMessage" role="status" aria-live="polite"></p>
</section>
''' + needle)

needle = "$('syncBtn').onclick=()=>{$('syncDialog').showModal();updateSyncUI()};"
assert js.count(needle) == 1, 'Could not locate Account dialog handler'
js = js.replace(needle, "$('syncBtn').onclick=()=>{$('syncDialog').showModal();updateSyncUI();if(session)refreshHouseholdMembers()};")
needle = "render();updateSyncUI();loadSupabase();"
assert js.count(needle) == 1, 'Could not locate Supabase startup handler'
js = js.replace(needle, '''// HOUSEHOLD SHARING: only existing authenticated members can call secured RPCs.
let householdRole = null;
function householdNote(message){$('householdMessage').textContent = message;}
async function refreshHouseholdMembers(){
 if(!session || !cloud || !householdId)return;
 const {data:members,error}=await cloud.rpc('list_household_members');
 if(error){householdNote('Household sharing needs the Supabase SQL upgrade. '+error.message);return;}
 const me=members.find(m=>m.user_id===session.user.id);
 householdRole=me?.member_role||'member';
 $('householdOwnerActions').hidden=householdRole!=='owner';
 $('householdMembers').replaceChildren();
 members.forEach(m=>{
   const line=document.createElement('div');line.className='household-member';
   const description=document.createElement('span');
   description.textContent=`${m.member_email} · ${m.member_role==='owner'?'Owner':'Member'}`;
   line.append(description);
   if(householdRole==='owner' && m.user_id!==session.user.id){
     const remove=document.createElement('button');remove.type='button';
     remove.className='danger';remove.textContent='Remove';
     remove.onclick=async()=>{
       if(!confirm(`Remove ${m.member_email} from your household?`))return;
       remove.disabled=true;
       const {error:removeError}=await cloud.rpc('remove_household_member',{p_user_id:m.user_id});
       householdNote(removeError?removeError.message:'Member removed.');
       await refreshHouseholdMembers();
     };
     line.append(remove);
   }
   $('householdMembers').append(line);
 });
}
$('createHouseholdInvite').onclick=async()=>{
 const button=$('createHouseholdInvite');button.disabled=true;
 try{
  const {data:code,error}=await cloud.rpc('create_household_invite');
  if(error)throw error;
  $('householdInviteCode').textContent=code;
  $('householdInviteResult').hidden=false;
  householdNote('Invitation created. Give the code only to the person you want to invite.');
 }catch(err){householdNote(err.message)}finally{button.disabled=false}
};
$('copyHouseholdInvite').onclick=async()=>{
 try{await navigator.clipboard.writeText($('householdInviteCode').textContent);householdNote('Invitation code copied.');}
 catch{householdNote('Copy the code shown above manually.');}
};
$('householdJoinForm').onsubmit=async event=>{
 event.preventDefault();
 const code=$('householdJoinCode').value.trim();
 if(!/^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(code)){
   householdNote('Enter the complete invitation code.');return;
 }
 if(!confirm('Joining this household will replace YOUR current personal grocery list and cannot be undone. Back up anything you want to keep. Continue?'))return;
 const button=$('joinHousehold');button.disabled=true;
 try{
   const {error}=await cloud.rpc('redeem_household_invite',{p_code:code});
   if(error)throw error;
   clearTimeout(saveTimer);saveTimer=null;
   await stopRealtime();householdId=null;
   await prepareAccount();
   $('householdJoinCode').value='';$('householdInviteResult').hidden=true;
   householdNote('Joined household! Your shared list is now active.');
   await refreshHouseholdMembers();
 }catch(err){householdNote(err.message)}finally{button.disabled=false}
};
render();updateSyncUI();loadSupabase();''')
# Update account UI on login, and reload membership after cloud list is available.
needle="householdId=id;\n await pull();"
assert js.count(needle)==1, 'Could not locate household setup flow'
js=js.replace(needle,"householdId=id;\n await pull();\n if($('syncDialog').open)await refreshHouseholdMembers();")

css += '''
/* Household sharing controls */
.household-panel{margin:18px 0;padding:16px;border:1px solid #e0e8de;border-radius:12px;background:#f8faf7}
.household-panel h4{margin:0 0 4px;color:#315f4b;font-size:16px}
.household-panel .household-member{display:flex;gap:10px;align-items:center;justify-content:space-between;padding:9px 0;border-bottom:1px solid #e0e8de;font-size:12px;overflow-wrap:anywhere}
.household-panel #householdOwnerActions{margin:12px 0}
.household-panel #householdInviteResult{margin:12px 0;padding:12px;background:white;border-radius:9px;overflow-wrap:anywhere}
.household-panel #householdInviteCode{display:block;font-size:12px;word-break:break-all;margin:8px 0}
.household-panel .household-warning{font-size:11px;color:#9a5428}
.household-panel #householdMessage{font-size:12px;min-height:16px}
.household-panel button{cursor:pointer}
'''
for name, content in [('index.html',html),('app.js',js),('styles.css',css)]:
    copy2(files[name], root / (name+'.before-household-sharing.bak'))
    files[name].write_text(content,encoding='utf-8')
print('Updated index.html, app.js and styles.css. Backups created as .bak files.')
print('NEXT: Run household-sharing-upgrade.sql in your USUALS Supabase project SQL Editor, then deploy updated files to Netlify.')
