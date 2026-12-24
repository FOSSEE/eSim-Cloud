/* eslint-disable camelcase */
import * as actions from './actions'
import api from '../../utils/Api'

// Action for Loading Gallery schematics
export const fetchGallery = () => (dispatch) => {
  const config = {
    headers: {
      'Content-Type': 'application/json'
    }
  }

  api.get('save/gallery', config)
    .then((res) => {
      dispatch({
        type: actions.FETCH_GALLERY,
        payload: res.data
      })
    })
    .catch((err) => { console.error(err) })
}

// Api call to delete the schematic in gallery [role required: Staff]
export const deleteGallerySch = (Id) => (dispatch, getState) => {
  const token = getState().authReducer.token

  // add headers
  const config = {
    headers: {
      'Content-Type': 'application/x-www-form-urlencoded'
    }
  }

  // If token available add to headers
  if (token) {
    config.headers.Authorization = `Token ${token}`
  }
  console.log('deleting ', Id)
  api
    .delete('save/gallery/' + Id, config)
    .then(
      (res) => {
        console.log('Called delete for: ', res)
        dispatch(fetchGallery())
      }
    )
    .catch((err) => { console.error(err) })
}
