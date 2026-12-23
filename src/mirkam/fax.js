export function faxNumber(value){
  if(typeof value!=='string')throw Error('מספר פקס חסר.');
  // Existing destinations may contain Israeli national notation.
  const result=/^0[2-9]\d{7,8}$/.test(value)?'+972'+value.slice(1):value;
  if(!/^\+[1-9]\d{7,14}$/.test(result))throw Error('מספר הפקס חייב להיות בפורמט בינלאומי תקין.');
  return result;
}
