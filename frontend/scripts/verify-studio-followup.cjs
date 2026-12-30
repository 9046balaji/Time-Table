const {chromium, expect}=require('@playwright/test');
(async()=>{
 const browser=await chromium.launch({headless:true,channel:'chrome'});
 try{
   const page=await browser.newPage({acceptDownloads:true});
   await page.goto('http://localhost/agent',{waitUntil:'networkidle'});
   await page.getByRole('tab',{name:'Quality',exact:true}).click();
   await page.getByText('Operational reports',{exact:true}).click();
   await page.getByRole('button',{name:'View report',exact:true}).click();
   const coverage=page.getByRole('region',{name:'Course backup coverage'});
   await expect(coverage.getByRole('columnheader',{name:'Recorded instructors'})).toBeVisible();
   const excel=page.waitForEvent('download');
   await coverage.getByRole('button',{name:'Excel',exact:true}).click();
   expect((await excel).suggestedFilename()).toMatch(/xlsx$/);
   const pdf=page.waitForEvent('download');
   await coverage.getByRole('button',{name:'PDF',exact:true}).click();
   expect((await pdf).suggestedFilename()).toMatch(/pdf$/);
   await page.getByRole('tab',{name:'Exams',exact:true}).click();
   await page.getByLabel('Exam preset').selectOption('LAB');
   await page.getByLabel('Student cohort').selectOption('CUSTOM');
   await page.getByLabel('Find sections').fill('IV AIML-A');
   await page.getByLabel('IV AIML-A',{exact:true}).check();
   await page.getByLabel('Papers per section').selectOption('1');
   await page.getByRole('button',{name:'Check papers and capacity'}).click();
   await expect(page.getByRole('region',{name:'Exam paper and capacity check'})).toBeVisible();
   await page.getByRole('tab',{name:'Disruptions',exact:true}).click();
   await page.getByRole('button',{name:'Academic policies',exact:true}).click();
   await page.getByRole('button',{name:'Audit protected periods'}).click();
   await expect(page.getByRole('region',{name:'Protected period audit'})).toBeVisible();
   await page.getByRole('tab',{name:'Substitutes',exact:true}).click();
   await page.getByText('Coordinator-approved qualifications',{exact:true}).click();
   await page.getByRole('button',{name:'Load approved qualifications'}).click();
   await expect(page.getByLabel('Qualification records (JSON)')).toBeVisible();
   console.log('Operational reports, Excel and PDF downloads, practical preflight, policy audit and qualification loading passed');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
