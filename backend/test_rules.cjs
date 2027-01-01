const {initializeTestEnvironment, assertSucceeds, assertFails} = require('@firebase/rules-unit-testing');
const {doc, setDoc, updateDoc, getDoc, deleteDoc, setLogLevel} = require('firebase/firestore');
const fs = require('node:fs');
async function run() {
  if (!process.env.FIRESTORE_EMULATOR_HOST) throw Error('Emulator required');
  setLogLevel('error');
  const env = await initializeTestEnvironment({
    projectId: 'demo-serisense',
    firestore: {rules: fs.readFileSync('firestore.rules','utf8')}
  });
  try {
    const alice = env.authenticatedContext('alice').firestore();
    const bob = env.authenticatedContext('bob').firestore();
    const profile = doc(alice, 'users/alice');
    await assertFails(setDoc(profile,{uid:'alice',role:'ADMIN'}));
    await assertFails(setDoc(profile,{uid:'bob',role:'farmer'}));
    await assertSucceeds(setDoc(profile,{uid:'alice',role:'farmer'}));
    await assertSucceeds(updateDoc(profile,{full_name:'Alice'}));
    await assertFails(updateDoc(profile,{role:'admin'}));
    await assertFails(updateDoc(profile,{uid:'bob'}));
    await assertFails(getDoc(doc(bob,'users/alice')));
    await assertFails(getDoc(doc(env.unauthenticatedContext().firestore(),'users/alice')));
    for (const collection of ['leafPredictions','silkwormDiagnoses','climateChecks']) {
      const path = 'users/alice/'+collection+'/one';
      await assertFails(setDoc(doc(alice,path),{uid:'alice'}));
      await env.withSecurityRulesDisabled(ctx=>setDoc(doc(ctx.firestore(),path),{uid:'alice'}));
      await assertSucceeds(getDoc(doc(alice,path)));
      await assertFails(getDoc(doc(bob,path)));
      await assertFails(updateDoc(doc(alice,path),{score:0}));
      await assertFails(deleteDoc(doc(alice,path)));
    }
    console.log('All 23 Firestore access assertions passed');
  } finally { await env.cleanup(); }
}
run().catch(e=>{console.error(e);process.exitCode=1});
