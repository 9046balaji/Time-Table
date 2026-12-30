const {chromium, expect} = require('@playwright/test');
const fs=require('fs');
const path=require('path');
(async()=>{
  const browser=await chromium.launch({headless:true,channel:'chrome'});
  const page=await browser.newPage({viewport:{width:1600,height:1100}});
  const errors=[];page.on('pageerror',error=>errors.push(error.message));
  const out=path.resolve(__dirname,'../../scratch/studio-corrected');fs.mkdirSync(out,{recursive:true});
  await page.goto('http://localhost/agent',{waitUntil:'networkidle'});
  await page.getByRole('tab',{name:'Timetable Builder',exact:true}).click();
  await expect(page.locator('.studio-native-week')).toHaveCount(1);
  await expect(page.locator('.studio-native-week td[data-testid]').first()).toBeVisible();
  await expect(page.getByText('Schedule health',{exact:true})).toHaveCount(0);
  await expect(page.getByRole('heading',{name:/Faculty & Course Allocation Matrix/})).toBeVisible();
  await page.screenshot({path:path.join(out,'builder.png'),fullPage:true});
  for(const mode of ['Faculty','Room']){
    await page.getByRole('button',{name:mode,exact:true}).click();
    const picker=page.locator('label.studio-field').filter({hasText:new RegExp(`^${mode}`)}).locator('select');
    await picker.waitFor({state:'visible'});await picker.selectOption({index:1});
    await expect(page.locator('.studio-native-week')).toHaveCount(1);
    console.log(mode,'view selected:',await picker.inputValue());
  }
  await page.getByRole('button',{name:'Class',exact:true}).click();
  await page.getByRole('tab',{name:'Disruptions',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Manage disruptions'})).toBeVisible();
  await expect(page.getByLabel('Relocation policy')).toBeVisible();
  await expect(page.getByRole('button',{name:'Preview repair',exact:true})).toHaveCount(0);
  await expect(page.getByText('Advanced diagnostics & specialized scenarios',{exact:true})).toHaveCount(0);
  await page.screenshot({path:path.join(out,'disruptions-venues.png'),fullPage:true});
  await page.getByRole('button',{name:'Faculty absence',exact:true}).click();
  await expect(page.getByLabel('Contingency strategy')).toBeVisible();
  await page.screenshot({path:path.join(out,'disruptions-faculty.png'),fullPage:true});
  await page.getByRole('button',{name:'Academic policies',exact:true}).click();
  await expect(page.getByRole('button',{name:/Run University-Wide Lunch Guard Audit/})).toHaveCount(1);
  for(const name of ['Substitutes','Exams','Quality']){
    await page.getByRole('tab',{name,exact:true}).click();await page.waitForTimeout(700);
    await page.screenshot({path:path.join(out,`${name.toLowerCase()}.png`),fullPage:true});
  }
  // Deterministic result-state checks use a fixture; no examination schedule is persisted.
  await page.route('**/api/v1/agent/exam/generate',route=>route.fulfill({json:{status:'COMPLETED',hard_violations:0,total_exams_scheduled:1,spacing_factor:.5,execution_time_ms:12,invigilator_duties_summary:{'Fixture invigilator':1},audit_report:{violations:[],hard_violations:0},scheduled_exams:[{date:'2026-11-10',session:'MORNING',section:'Fixture section',subject:'Fixture paper',time_window:'09:30–12:30',allocated_rooms:['Fixture hall'],invigilators:['Fixture invigilator'],course_teachers:[]}]}}));
  await page.getByRole('tab',{name:'Exams',exact:true}).click();
  await page.getByRole('button',{name:'Generate exam timetable',exact:true}).click();
  await expect(page.getByRole('columnheader',{name:'Exam Date',exact:true})).toBeVisible();
  await page.getByRole('button',{name:'Calendar',exact:true}).click();
  await expect(page.getByRole('columnheader',{name:'Exam Date',exact:true})).toHaveCount(0);
  await page.getByRole('tab',{name:'Validation & Export',exact:true}).click();
  await expect(page.getByText('No hard conflicts reported by the exam validator.',{exact:true})).toBeVisible();
  await page.getByRole('tab',{name:'Timetable Builder',exact:true}).click();
  await page.setViewportSize({width:600,height:900});
  await expect(page.locator('.studio-native-week')).not.toBeVisible();
  await expect(page.locator('.studio-native-days')).toBeVisible();
  await page.screenshot({path:path.join(out,'builder-compact.png'),fullPage:true});
  console.log('One institutional grid; allocation visible; no health strip; one incident interface; exam displays exclusive; compact day view verified.');
  console.log('Runtime errors:',JSON.stringify(errors));
  fs.writeFileSync(path.join(out,'result.json'),JSON.stringify({runtimeErrors:errors,examResults:'fixture',checks:'passed'},null,2));
  await browser.close();if(errors.length)process.exitCode=1;
})().catch(error=>{console.error(error);process.exit(1);});
