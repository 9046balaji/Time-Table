import { redirect } from 'next/navigation';

export default function SubstitutePage() {
  redirect('/agent?tab=substitute');
}

