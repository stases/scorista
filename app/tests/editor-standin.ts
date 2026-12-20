// Fixed editor responses for the structure screen. Screenshots can supply rows from a rendered score.
import type { CommandRequest, DocumentModel, EditorClient, LabelMatch, Op, PartInfo, Reason, StructureStaff, StructureSystem, StructureView } from '../src/shared/editor';

/** The stand-in's reading of a split (`value` true, before the staff) or join (`value` false, at the first staff of the
 * lower system) of the systems of one page. Anything else leaves the systems as they are. */
export function breakSystems(systems: StructureSystem[], op: Extract<Op, { op: 'structure.break' }>): StructureSystem[] {
  const boxOf = (staves: StructureStaff[]): StructureSystem['box'] => [Math.min(...staves.map((r) => r.box[0])), staves[0].box[1],
    Math.max(...staves.map((r) => r.box[2])), staves.at(-1)!.box[3]];
  const k = systems.findIndex((s) => s.page === op.target.page && s.staves.some((r) => r.staff_id === op.target.staff));
  if (k < 0) return systems;
  const sys = systems[k], i = sys.staves.findIndex((r) => r.staff_id === op.target.staff);
  if (op.value) {
    if (i === 0) return systems;
    const upper = sys.staves.slice(0,i), lower = sys.staves.slice(i);
    return [...systems.slice(0,k), { ...sys,staves:upper,box:boxOf(upper),joined:null },
      { ...sys,system:sys.system+'/'+op.target.staff,staves:lower,box:boxOf(lower),joined:null }, ...systems.slice(k+1)];
  }
  const above = systems[k-1];
  if (i !== 0 || !above || above.page !== sys.page) return systems;
  const staves = [...above.staves,...sys.staves];
  return [...systems.slice(0,k-1), { ...above,staves,box:boxOf(staves),joined:null }, ...systems.slice(k+1)];
}

const parts: PartInfo[] = ['Flute','Oboe','Horn',null,null,null,null,null].map((name,i) => ({
  id:'p'+i, name, staves:1, anchor:{ page:'0001',staff:'st'+(i+1) },
}));
const rows: StructureStaff[] = parts.map((p,i) => ({ staff_id:p.anchor.staff, part:p.id, decided:'clefs',
  box:[80,30+i*30,400,40+i*30], label:{ block:'t'+i, box:[15,30+i*30,65,40+i*30], text:p.name } }));
export const sampleView: StructureView = {
  revision:3,settings:{ instrument_rows:'ask' },parts,
  systems:[
    { page:'0001',system:'sy1',box:[80,30,400,250],joined:null,staves:rows },
    { page:'0002',system:'sy1',box:[80,30,400,100],staves:rows.slice(0,3),
      joined:{ kind:'split',layout_systems:['s2'],text:'Page 2: one system read as two.' } },
    { page:'0002',system:'sy2',box:[80,150,400,220],staves:rows.slice(4,7).map((row,i) =>
      ({ ...row,part:[parts[0],parts[5],parts[1]][i].id,label:null })),
      joined:{ kind:'split',layout_systems:['s2'],text:'Page 2: one system read as two.' } },
    { page:'0003',system:'sy1',box:[80,30,400,100],staves:rows.slice(0,3),
      joined:{ kind:'joined',layout_systems:['s1','s2'],text:'Page 3: two systems read as one.' } },
  ],
  questions:[
    { id:'label',kind:'unread_label',page:'0001',system:'sy1',text:'Unread label',sub:'',systems:[],staves:['st1'],options:[] },
    { id:'pairs',kind:'two_fits',page:'0002',system:'sy1',text:'Two fits',sub:'',systems:[],staves:['st1','st2'],options:[['p0','p1'],['p1','p2']] },
    { id:'short',kind:'fewer_staves',page:'0003',system:'sy1',text:'Short system',sub:'',systems:[],staves:['st1','st2','st3'],options:[] },
  ],
};

export function structureClient(initial = sampleView, found?: LabelMatch[], structureFirst = true, notices?: Reason[]) {
  let view = structuredClone(initial);
  const writes: CommandRequest[] = [], lookups: { page: string; block: string }[] = [];
  const history: string[] = [];
  const past: StructureView[] = [], future: StructureView[] = [];
  const unavailable = () => { throw new Error('Outside the structure fixture'); };
  const client: EditorClient = {
    structure: async () => ({ ...view, questions: view.settings.instrument_rows === 'auto' ? [] : view.questions }),
    document: async (): Promise<DocumentModel> => ({
      revision:view.revision,title:'Symphony',settings:view.settings,undo:past.length ? { label:'Set instrument' } : null,redo:future.length ? { label:'Set instrument' } : null,
      parts:view.parts,bars:[],cells:[],progress:{ checked:4,total:12 },questions:view.questions.length,
      structure_first:structureFirst && view.settings.instrument_rows === 'ask' && !!view.questions.length,classes:[],cursor:null,
      notices,
    }),
    settings:async (settings) => { view = { ...view,settings,revision:view.revision+1 }; return { revision:view.revision }; },
    match:async (page,block) => {
      lookups.push({ page,block });
      if (found) return found;
      return view.systems.filter((s) => s.page !== page).flatMap((s) => {
        const row = s.staves.find((r) => r.label?.block === block);
        return row?.label ? [{ page:s.page,system:s.system,staff:row.staff_id,block,box:row.label.box }] : [];
      });
    },
    command:async (request) => {
      writes.push(request); past.push(structuredClone(view)); future.length = 0;
      for (const op of request.ops) {
        if (op.op === 'part.name') view = { ...view,parts:view.parts.map((p) =>
          p.anchor.page === op.target.page && p.anchor.staff === op.target.staff ? { ...p,name:op.value } : p) };
        if (op.op === 'structure.assign') {
          view = { ...view,systems:view.systems.map((s) => ({ ...s,staves:s.staves.map((r) => {
            const a = op.value.staves.find((v) => v.page === s.page && v.staff === r.staff_id);
            const part = a && view.parts.find((p) => p.anchor.page === a.part_of.page && p.anchor.staff === a.part_of.staff);
            return part ? { ...r,part:part.id,decided:'user' } : r;
          }) })), questions:view.questions.filter((q) =>
            !q.staves.every((id) => op.value.staves.some((r) => r.page === q.page && r.staff === id))) };
        }
        if (op.op === 'structure.break') view = { ...view,systems:breakSystems(view.systems,op) };
      }
      view = { ...view,revision:view.revision+1 };
      return { revision:view.revision,label:request.label,transaction:'t1',pages:[],cells:[],reopened:[],created:[] };
    },
    undo:async () => {
      history.push('undo'); future.push(view); view = { ...past.pop()!,revision:view.revision+1,settings:view.settings };
      return { revision:view.revision,transaction:'t1',label:'Set instrument',pages:[] };
    },
    redo:async () => {
      history.push('redo'); past.push(view); view = { ...future.pop()!,revision:view.revision+1,settings:view.settings };
      return { revision:view.revision,transaction:'t1',label:'Set instrument',pages:[] };
    },
    exportSummary:async () => ({ revision:view.revision,checked:4,total:12,doubtful:3,edited:0,questions:view.questions.length,
      systems_joined:['Page 2: one system read as two.'],notices,parts:['Violin I','Violin II','Viola','Violoncello'].map((name,i) => ({
        id:'p'+i,name,checked:[['1–3'],[],['1'],[]][i],unchecked:[[],['1–3'],['2–3'],['1–3']][i],doubtful:[],
      })) }),
    bar:unavailable,play:unavailable,cursor:unavailable,
  };
  return { client,writes,lookups,history };
}
